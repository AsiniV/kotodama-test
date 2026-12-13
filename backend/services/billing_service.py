"""Subscription purchases, monthly grants and typed token accounting."""

import logging
from contextlib import asynccontextmanager, nullcontext
from datetime import UTC, datetime
from typing import Literal, Optional
from uuid import UUID, uuid4

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from backend.core.config import get_settings
from backend.db.billing import TOKEN_TYPES, month_offset, utc
from backend.db.session import get_db_session
from backend.models.schemas import (
    CreditLedger, GenerationHistory, Plan, ProjectTokenReservation, Purchase, Subscription, TokenLedger, User,
)

logger = logging.getLogger("kotodama.services.billing")


def parse_user_id(user_id) -> Optional[int]:
    try:
        return int(str(user_id))
    except (TypeError, ValueError):
        return None


def billing_user_id(value: int | str) -> int:
    uid = parse_user_id(value)
    if uid is None:
        raise ValueError("A numeric billing user ID is required")
    return uid


def now_utc() -> datetime:
    return datetime.now(UTC)


def operation_key(operation: str, user_id: int, key: str) -> str:
    if not isinstance(key, str) or not key.strip():
        raise ValueError("An idempotency key is required")
    return f"{operation}:{user_id}:{key}"


class BillingService:
    def __init__(self):
        self.settings = get_settings()

    @asynccontextmanager
    async def account_transaction(self, user_id: int):
        """Serialize balance checks and ledger writes, even for the first subscription."""
        async with get_db_session() as db:
            if db.get_bind().dialect.name == "sqlite":
                await db.execute(text("BEGIN IMMEDIATE"))
            user = await db.scalar(select(User.id).where(User.id == user_id).with_for_update())
            if user is None:
                raise ValueError("Unknown billing user")
            yield db

    @staticmethod
    def _active_subscription(user_id, at):
        return (
            select(Subscription)
            .select_from(Subscription)
            .join(Plan)
            .where(
                Subscription.user_id == user_id,
                Subscription.status == "active",
                Subscription.period_start <= at,
                Subscription.period_end > at,
                Plan.is_active.is_(True),
            )
        )

    async def get_user_subscription(self, user_id: int | str) -> Subscription | None:
        uid = parse_user_id(user_id)
        if uid is None:
            return None
        async with get_db_session() as db:
            return await db.scalar(self._active_subscription(uid, now_utc()))

    async def get_plan_features(self, plan_code: str) -> dict:
        async with get_db_session() as db:
            plan = await db.get(Plan, plan_code)
            if plan is None:
                raise ValueError("Unknown plan")
            return plan.features

    async def active_plan(self, user_id: int, db: AsyncSession) -> Plan | None:
        return await db.scalar(self._active_subscription(user_id, now_utc()).with_only_columns(Plan))

    async def get_user_features(self, user_id: int, db: AsyncSession) -> dict:
        plan = await self.active_plan(user_id, db)
        if plan is not None:
            return plan.features
        return {
            "can_download": True,
            "watermark": True,
            "source_code_export": False,
            "priority_queue": False,
            "white_label": False,
            "api_access": False,
            "commercial_license": False,
            "seats": 0,
            "addons_allowed": False,
            "export_formats": [],
        }

    @staticmethod
    async def balance_in_session(db: AsyncSession, user_id: int) -> dict[str, int]:
        rows = await db.execute(
            select(TokenLedger.token_type, func.sum(TokenLedger.delta))
            .where(TokenLedger.user_id == user_id)
            .group_by(TokenLedger.token_type)
        )
        return dict.fromkeys(TOKEN_TYPES, 0) | dict(rows.all())

    async def get_balance(self, user_id: int | str) -> dict[str, int]:
        user_id = billing_user_id(user_id)
        async with get_db_session() as db:
            return await self.balance_in_session(db, user_id)

    async def available_tokens(self, db: AsyncSession, user_id: int, token: str) -> int:
        reserved = await db.scalar(select(func.count()).select_from(ProjectTokenReservation).where(
            ProjectTokenReservation.user_id == user_id, ProjectTokenReservation.token_type == token,
        ))
        return (await self.balance_in_session(db, user_id))[token] - reserved

    async def adjust_credits(self, user_id: int, token: str, delta: int, admin_id: int, key: str) -> CreditLedger:
        """Post a signed adjustment under the same account lock as generation admission."""
        if token not in TOKEN_TYPES or type(delta) is not int or delta == 0:
            raise ValueError("Expected a token type and a nonzero integer delta")
        key = operation_key("admin-adjust", user_id, key)
        actor = f"admin:{admin_id}"
        async with self.account_transaction(user_id) as db:
            previous = await db.scalar(select(CreditLedger).where(CreditLedger.idempotency_key == key))
            if previous:
                if (previous.token_type, previous.delta, previous.ref_id) != (token, delta, actor):
                    raise ValueError("Adjustment key already used for a different posting")
                return previous
            if delta < 0 and -delta > await self.available_tokens(db, user_id, token):
                raise ValueError("Adjustment exceeds the unreserved balance")
            entry = CreditLedger(user_id=user_id, token_type=token, delta=delta, reason="admin_adjust",
                                 ref_id=actor, idempotency_key=key)
            db.add(entry)
            await db.flush()
            return entry

    @staticmethod
    def _entry(db, user_id, token, delta, reason, ref, key, project_id=None):
        db.add(
            TokenLedger(
                user_id=user_id,
                project_id=project_id,
                token_type=token,
                delta=delta,
                reason=reason,
                ref_id=str(ref),
                idempotency_key=key,
            )
        )

    async def consume(
        self,
        user_id: int | str,
        token_type: Literal["generation", "edit"],
        idempotency_key: str,
        *,
        success: bool,
        project_id: str | None = None,
        ref_id: str | None = None,
        locked_db: AsyncSession | None = None,
    ) -> bool:
        """Charge one token. A replay succeeds only while its debit is outstanding."""
        if token_type not in TOKEN_TYPES:
            raise ValueError("Unknown token type")
        if success is not True:
            return False
        user_id = billing_user_id(user_id)
        project_id = str(UUID(str(project_id))) if project_id is not None else None
        key = operation_key("consume", user_id, idempotency_key)
        ref = str(ref_id) if ref_id is not None else idempotency_key
        async with nullcontext(locked_db) if locked_db is not None else self.account_transaction(user_id) as db:
            previous = await db.scalar(select(TokenLedger).where(TokenLedger.idempotency_key == key))
            if previous:
                if (previous.token_type, previous.project_id, previous.ref_id) != (token_type, project_id, ref):
                    raise ValueError("Consume key already used for a different operation")
                refund = await db.scalar(select(TokenLedger.id).where(
                    TokenLedger.idempotency_key == f"refund:{previous.id}"
                ))
                return refund is None
            if (await self.balance_in_session(db, user_id))[token_type] < 1:
                return False
            self._entry(db, user_id, token_type, -1, "consume", ref, key, project_id)
            return True

    async def refund_on_failed_playtest(
        self, user_id: int | str, consume_key: str, *, locked_db: AsyncSession | None = None,
    ) -> bool:
        """Reverse only the referenced debit, once, including after a plan expires."""
        user_id = billing_user_id(user_id)
        key = operation_key("consume", user_id, consume_key)
        async with nullcontext(locked_db) if locked_db is not None else self.account_transaction(user_id) as db:
            debit = await db.scalar(select(TokenLedger).where(TokenLedger.idempotency_key == key))
            if debit is None:
                return False
            refund_key = f"refund:{debit.id}"
            if not await db.scalar(select(TokenLedger.id).where(TokenLedger.idempotency_key == refund_key)):
                self._entry(
                    db, user_id, debit.token_type, -debit.delta, "refund", debit.id, refund_key, debit.project_id
                )
            return True

    async def reconcile_token(
        self, db: AsyncSession, reservation: ProjectTokenReservation, job_status: str | None,
    ) -> bool:
        """Return whether this operation is paid. Caller holds the account lock.

        Only a terminal job authorizes a new posting. With no job, preserve
        whatever actually settled before the upgrade, including a refund.
        """
        uid, op = reservation.user_id, reservation.operation_id
        token, pid = reservation.token_type, reservation.project_id
        if token not in TOKEN_TYPES or job_status not in (None, "completed", "failed"):
            raise ValueError("Invalid reservation or nonterminal job")
        debit = await db.scalar(select(TokenLedger).where(
            TokenLedger.idempotency_key == operation_key("consume", uid, op),
        ))
        if debit is None:
            if job_status != "completed":
                return False
            return await self.consume(uid, token, op, success=True, project_id=pid, locked_db=db)

        if (debit.user_id, debit.project_id, debit.token_type, debit.reason, debit.delta, debit.ref_id) != (
            uid, pid, token, "consume", -1, op,
        ):
            raise ValueError("Debit does not match reservation")
        refund = await db.scalar(select(TokenLedger).where(TokenLedger.idempotency_key == f"refund:{debit.id}"))
        if refund:
            if (refund.user_id, refund.project_id, refund.token_type, refund.reason, refund.delta, refund.ref_id) != (
                uid, pid, token, "refund", 1, str(debit.id),
            ):
                raise ValueError("Refund does not match debit")
            return False
        if job_status == "failed":
            await self.refund_on_failed_playtest(uid, op, locked_db=db)
            return False
        return True

    async def _record_purchase(self, db, user_id, plan, kind, amount, grants, key, external_id, period_start=None):
        receipt = Purchase(
            user_id=user_id,
            plan_code=plan.code,
            kind=kind,
            amount_cents=amount,
            tokens_granted=grants,
            status="completed",
            external_id=external_id,
            idempotency_key=key,
            period_start=period_start,
        )
        db.add(receipt)
        await db.flush()
        reason = "grant" if kind == "subscription" else "addon"
        for token, count in grants.items():
            if count:
                self._entry(db, user_id, token, count, reason, receipt.id, f"purchase:{receipt.id}:{token}")
        return receipt

    async def purchase_addon(
        self, user_id: int | str, kind: str, idempotency_key: str, *, quantity: int = 1, external_id: str | None = None
    ) -> Purchase:
        if kind not in ("generation_addon", "edit_addon") or type(quantity) is not int or quantity < 1:
            raise ValueError("Expected a supported add-on and positive integer quantity")
        grants = {kind.removesuffix("_addon"): quantity}
        user_id = billing_user_id(user_id)
        key = operation_key("purchase", user_id, idempotency_key)
        async with self.account_transaction(user_id) as db:
            previous = await db.scalar(select(Purchase).where(Purchase.idempotency_key == key))
            if previous:
                if (previous.kind, previous.tokens_granted, previous.external_id) != (kind, grants, external_id):
                    raise ValueError("Purchase key already used for a different order")
                return previous
            sub = await db.scalar(self._active_subscription(user_id, now_utc()))
            if sub is None:
                raise ValueError("An active subscription is required for add-ons")
            plan = await db.get(Plan, sub.plan_code)
            if not plan.features["addons_allowed"]:
                raise ValueError("Add-ons disabled for this plan")
            return await self._record_purchase(
                db, user_id, plan, kind, plan.addon_prices[kind] * quantity, grants, key, external_id
            )

    async def _rollover(self, db, sub, plan, start, cap):
        """Clip only the old balance. The new month's grant is a separate posting."""
        if type(cap) is not int or not 0 <= cap <= plan.rollover_cap:
            raise ValueError("Invalid rollover cap")
        balance = await self.balance_in_session(db, sub.user_id)
        for token in TOKEN_TYPES:
            excess = balance[token] - cap * plan.monthly_grants[token]
            if excess > 0:
                ref = f"{sub.id}:{start.isoformat()}"
                # A late refund between an explicit rollover and renewal can require another adjustment.
                last_entry = await db.scalar(
                    select(func.max(TokenLedger.id)).where(
                        TokenLedger.user_id == sub.user_id, TokenLedger.token_type == token
                    )
                )
                self._entry(db, sub.user_id, token, -excess, "rollover", ref, f"rollover:{ref}:{token}:{last_entry}")
        sub.rollover_period_start = start

    @staticmethod
    async def _subscription_for_renewal(db, user_id):
        sub = await db.scalar(
            select(Subscription).where(Subscription.user_id == user_id, Subscription.status == "active")
        )
        if sub is None:
            raise ValueError("No subscription to renew")
        plan = await db.get(Plan, sub.plan_code)
        if not plan.is_active:
            raise ValueError("Plan is unavailable")
        return sub, plan

    @staticmethod
    def _check_renewal(sub, start):
        if start != utc(sub.period_end) or start > now_utc():
            raise ValueError("Expected the due renewal boundary")

    async def apply_rollover(self, user_id: int | str, period_start: datetime, cap: int | None = None) -> None:
        user_id = billing_user_id(user_id)
        start = utc(period_start)
        async with self.account_transaction(user_id) as db:
            sub, plan = await self._subscription_for_renewal(db, user_id)
            if utc(sub.period_start) == start:
                return  # The grant for this period is already available.
            self._check_renewal(sub, start)
            await self._rollover(db, sub, plan, start, plan.rollover_cap if cap is None else cap)

    async def _open_period(self, db, sub, plan, start, key, external_id):
        await self._rollover(db, sub, plan, start, plan.rollover_cap)
        sub.period_start = start
        sub.period_end = month_offset(start, anchor_day=sub.anchor_day)
        sub.seats = plan.features["seats"]
        return await self._record_purchase(
            db, sub.user_id, plan, "subscription", plan.price_cents, plan.monthly_grants, key, external_id, start
        )

    async def monthly_grant(
        self, user_id: int | str, period_start: datetime, *, external_id: str | None = None
    ) -> Purchase | None:
        """Post a confirmed monthly renewal. The UTC period boundary identifies retries."""
        user_id = billing_user_id(user_id)
        start = utc(period_start)
        async with self.account_transaction(user_id) as db:
            prior = await db.scalar(select(Purchase).where(Purchase.user_id == user_id, Purchase.period_start == start))
            if prior:
                if external_id is not None and prior.external_id != external_id:
                    raise ValueError("Different payment already recorded for this period")
                return prior
            sub, plan = await self._subscription_for_renewal(db, user_id)
            if start == utc(sub.period_start):
                return None  # The legacy migration already posted this month's grant.
            self._check_renewal(sub, start)
            return await self._open_period(db, sub, plan, start, f"renewal:{user_id}:{start.isoformat()}", external_id)

    async def change_plan(
        self,
        user_id: int | str,
        plan_code: str,
        idempotency_key: str,
        *,
        external_id: str | None = None,
        stripe_subscription_id: str | None = None,
    ) -> Purchase:
        """Record a confirmed plan purchase. A switch opens a new paid month immediately."""
        user_id = billing_user_id(user_id)
        key = operation_key("purchase", user_id, idempotency_key)
        async with self.account_transaction(user_id) as db:
            prior = await db.scalar(select(Purchase).where(Purchase.idempotency_key == key))
            if prior:
                if (prior.kind, prior.plan_code, prior.external_id) != ("subscription", plan_code, external_id):
                    raise ValueError("Purchase key already used for a different order")
                return prior
            plan = await db.get(Plan, plan_code)
            if plan is None or not plan.is_active:
                raise ValueError("Plan is unavailable")
            start = now_utc()
            sub = await db.scalar(
                select(Subscription).where(Subscription.user_id == user_id, Subscription.status == "active")
            )
            if sub is None:
                sub = Subscription(user_id=user_id, status="active")
                db.add(sub)
            elif sub.plan_code == plan_code and utc(sub.period_end) > start:
                raise ValueError("Plan already active")
            if stripe_subscription_id is not None:
                sub.stripe_subscription_id = stripe_subscription_id
            sub.plan_code = plan_code
            sub.anchor_day = start.day
            await db.flush()
            return await self._open_period(db, sub, plan, start, key, external_id)

    # Compatibility with the existing generation endpoint and its billing switch.
    async def get_user_credits(self, user_id):
        uid = parse_user_id(user_id)
        return (await self.get_balance(uid))["generation"] if uid is not None else 0

    async def check_credits_sufficient(self, user_id, required_credits):
        return not self.settings.billing_enabled or await self.get_user_credits(user_id) >= required_credits

    def calculate_generation_cost(self, wizard_input):
        return 1  # One successful generation consumes one generation token.

    async def deduct_credits(self, user_id, amount, project_id, attempt_number, generation_id=None, *, success=False):
        if not self.settings.billing_enabled:
            return True
        uid = parse_user_id(user_id)
        if uid is None or amount != 1:
            return False
        return await self.consume(uid, "generation", project_id, success=success, project_id=project_id)

    async def refund_credits(self, user_id, amount, reason, project_id=None):
        if not self.settings.billing_enabled:
            return True
        uid = parse_user_id(user_id)
        return bool(
            uid is not None and amount == 1 and project_id and await self.refund_on_failed_playtest(uid, project_id)
        )

    async def upgrade_subscription(self, user_id, new_plan, stripe_subscription_id=None):
        uid = parse_user_id(user_id)
        if uid is None:
            return False
        sub = await self.get_user_subscription(uid)
        if sub and sub.plan_code == new_plan and sub.stripe_subscription_id == stripe_subscription_id:
            return True
        await self.change_plan(uid, new_plan, str(uuid4()), stripe_subscription_id=stripe_subscription_id)
        return True

    async def record_generation_attempt(
        self,
        project_id: str,
        attempt_number: int,
        request_type: Literal["create", "update", "incremental"],
        affected_modules: Optional[list[str]] = None,
        error_message: Optional[str] = None,
        stability_score: Optional[float] = None,
        playtest_report: Optional[dict] = None,
    ) -> int:
        """
        Record a generation attempt in history.
        
        Returns the generation history ID for later credit charging.
        """
        async with get_db_session() as session:
            gen_history = GenerationHistory(
                project_id=project_id,
                attempt_number=attempt_number,
                status="running",
                request_type=request_type,
                affected_modules=affected_modules or [],
                error_message=error_message,
                stability_score=stability_score,
                playtest_report=playtest_report,
                credits_charged=0,  # Updated on completion
            )

            session.add(gen_history)
            await session.commit()
            await session.refresh(gen_history)

            return gen_history.id

    async def update_generation_status(
        self,
        generation_id: int,
        status: Literal["pending", "running", "success", "failed", "rolled_back"],
        error_message: Optional[str] = None,
        stability_score: Optional[float] = None,
        playtest_report: Optional[dict] = None,
        credits_charged: int = 0,
    ) -> bool:
        """Update generation history record with final status."""
        async with get_db_session() as session:
            result = await session.execute(
                select(GenerationHistory)
                .where(GenerationHistory.id == generation_id)
            )
            gen_history = result.scalar_one_or_none()

            if not gen_history:
                logger.error(f"Generation history {generation_id} not found")
                return False

            gen_history.status = status
            gen_history.error_message = error_message
            gen_history.stability_score = stability_score
            gen_history.playtest_report = playtest_report
            gen_history.credits_charged = credits_charged
            gen_history.completed_at = datetime.now()

            await session.commit()

            return True


# Singleton instance
_billing_service: Optional[BillingService] = None


def get_billing_service() -> BillingService:
    """Get or create billing service singleton."""
    global _billing_service
    if _billing_service is None:
        _billing_service = BillingService()
    return _billing_service
