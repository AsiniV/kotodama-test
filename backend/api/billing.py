"""Authenticated add-on orders and admission checks for billable project runs."""
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.api.ownership import CurrentUser
from backend.models.schemas import Plan, ProjectTokenReservation, Purchase
from backend.services.billing_service import BillingService, get_billing_service, operation_key

router = APIRouter()
TokenType = Literal["generation", "edit"]


def subscription_required(status: int) -> HTTPException:
    return HTTPException(status, {"code": "SUBSCRIPTION_REQUIRED", "message": "An active subscription is required."})


async def require_available_token(
    billing: BillingService, db: AsyncSession, user_id: int, token: TokenType,
) -> None:
    """Called under the billing account lock before creating a reservation."""
    plan = await billing.active_plan(user_id, db)
    if token == "generation" and plan is None:
        raise subscription_required(402)
    reserved = await db.scalar(select(func.count()).select_from(ProjectTokenReservation).where(
        ProjectTokenReservation.user_id == user_id, ProjectTokenReservation.token_type == token,
    ))
    if (await billing.balance_in_session(db, user_id))[token] > reserved:
        return
    # An edit token can outlive a subscription. Quote the entry plan in that case.
    catalog = plan or await db.get(Plan, "premium")
    kind = f"{token}_addon"
    cents = catalog.addon_prices[kind]
    raise HTTPException(402, {
        "code": f"NO_{token.upper()}_TOKEN",
        "message": f"No {token} token available. An additional token costs ${cents / 100:g}.",
        "addon": {"kind": kind, "price_cents": cents, "currency": "USD"},
    })


class AddonOrder(BaseModel):
    kind: Literal["generation_addon", "edit_addon"]
    idempotency_key: str = Field(default_factory=lambda: str(uuid4()), min_length=1, max_length=128, pattern=r"\S")


@router.post("/addons", status_code=202)
async def order_addon(request: AddonOrder, user: CurrentUser):
    """Open a one-token order. Only confirmed payments may grant ledger tokens."""
    billing = get_billing_service()
    async with billing.account_transaction(user.id) as db:
        plan = await billing.active_plan(user.id, db)
        if plan is None:
            raise subscription_required(403)
        if not plan.features["addons_allowed"]:
            raise HTTPException(403, "Add-ons disabled for this plan")
        key = operation_key("addon-order", user.id, request.idempotency_key)
        order = await db.scalar(select(Purchase).where(Purchase.idempotency_key == key))
        if order is None:
            order = Purchase(
                user_id=user.id, kind=request.kind, plan_code=plan.code, tokens_granted={},
                amount_cents=plan.addon_prices[request.kind], status="pending", idempotency_key=key,
            )
            db.add(order)
            await db.flush()
        elif order.kind != request.kind:
            raise HTTPException(409, "Order key already used for a different add-on")
        return {"order_id": order.id, "status": order.status, "kind": order.kind, "amount_cents": order.amount_cents}
