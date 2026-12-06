"""Install the billing catalog and migrate the phase 19 subscription table in place."""

from calendar import monthrange
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import Connection, DateTime, column, inspect, select, text

from backend.models.schemas import Plan, Subscription, TokenLedger

TOKEN_TYPES = ("generation", "edit")
LEGACY_PLANS = {"starter": "premium", "pro": "premium", "studio": "diamond"}


def utc(value: datetime) -> datetime:
    # SQLite returns timezone-naive timestamps for UTC values.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def month_offset(start: datetime, months: int = 1, anchor_day: int | None = None) -> datetime:
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    return start.replace(year=year, month=month + 1, day=min(anchor_day or start.day, monthrange(year, month + 1)[1]))


# These quantities are persisted in PostgreSQL INTEGER columns on purchase or renewal.
PositiveAmount = Annotated[int, Field(gt=0, le=2**31 - 1)]
NonNegativeAmount = Annotated[int, Field(ge=0, le=2**31 - 1)]


class Grants(BaseModel):
    generation: NonNegativeAmount
    edit: NonNegativeAmount


class AddonPrices(BaseModel):
    generation_addon: PositiveAmount
    edit_addon: PositiveAmount


class Features(BaseModel):
    can_download: bool
    watermark: bool
    export_formats: list[str]
    source_code_export: bool
    priority_queue: bool
    white_label: bool
    api_access: bool
    commercial_license: bool
    seats: PositiveAmount
    addons_allowed: bool


class PlanConfig(BaseModel):
    kind: Literal["subscription"]
    billing_period: Literal["month"]
    price_cents: PositiveAmount
    monthly_grants: Grants
    rollover_cap: NonNegativeAmount
    features: Features
    addon_prices: AddonPrices
    is_active: bool


def seed_plans(conn: Connection, path: Path) -> dict[str, PlanConfig]:
    plans = TypeAdapter(dict[str, PlanConfig]).validate_json(path.read_bytes(), strict=True)
    if plans.keys() != {"premium", "diamond"}:
        raise ValueError("Billing catalog must define premium and diamond")
    table = Plan.__table__
    existing = {row.code: row for row in conn.execute(select(table)).mappings()}
    for code, config in plans.items():
        if code in existing and existing[code].admin_managed:
            plans[code] = PlanConfig.model_validate(existing[code])
            continue
        values = config.model_dump()
        statement = (table.update().where(table.c.code == code, table.c.admin_managed.is_(False))
                     if code in existing else table.insert().values(code=code))
        conn.execute(statement.values(**values))
    return plans


def migrate_subscriptions(conn: Connection, plans: dict[str, PlanConfig]) -> None:
    """Preserve subscription IDs and provider references, including inactive history."""
    if "plan_type" not in {c["name"] for c in inspect(conn).get_columns("subscriptions")}:
        return

    # Untyped legacy credits have no defined exchange rate. Retain the original
    # terms for reconciliation without treating them as spendable typed tokens.
    conn.exec_driver_sql(
        """
        CREATE TABLE legacy_subscription_terms AS
        SELECT id AS subscription_id, user_id, plan_type, credits_total, credits_remaining,
               is_active, current_period_start, current_period_end
        FROM subscriptions
    """
    )
    timestamp = DateTime(timezone=True).compile(dialect=conn.dialect)
    for ddl in (
        "RENAME COLUMN current_period_start TO period_start",
        "RENAME COLUMN current_period_end TO period_end",
        "ADD COLUMN plan_code VARCHAR(50) REFERENCES plans(code)",
        "ADD COLUMN status VARCHAR(16) NOT NULL DEFAULT 'inactive'",
        "ADD COLUMN seats INTEGER NOT NULL DEFAULT 0",
        f"ADD COLUMN rollover_period_start {timestamp}",
        "ADD COLUMN anchor_day INTEGER",
    ):
        conn.exec_driver_sql("ALTER TABLE subscriptions " + ddl)

    table = Subscription.__table__
    rows = (
        conn.execute(select(table, column("plan_type"), column("is_active")).order_by(table.c.id.desc()))
        .mappings()
        .all()
    )
    active_users = set()
    now = datetime.now(UTC)
    for row in rows:
        code = LEGACY_PLANS.get(row.plan_type)
        start = utc(row.period_start) if row.period_start else None
        end = utc(row.period_end) if row.period_end else None
        status = "inactive"
        if code and row.is_active and row.user_id not in active_users:
            # The old upgrade method wrote two consecutive now() values for a monthly term.
            if start and end and start.date() == end.date():
                start = end = None
            start = start or (month_offset(end, -1) if end else now)
            end = end or month_offset(start)
            status = "active" if end > now else "expired"
            if status == "active":
                active_users.add(row.user_id)
                for token, count in plans[code].monthly_grants.model_dump().items():
                    if count:
                        conn.execute(
                            TokenLedger.__table__.insert().values(
                                user_id=row.user_id,
                                token_type=token,
                                delta=count,
                                reason="grant",
                                ref_id=f"legacy-subscription:{row.id}",
                                idempotency_key=f"migration:{row.id}:{token}",
                            )
                        )
        conn.execute(
            table.update()
            .where(table.c.id == row.id)
            .values(
                plan_code=code,
                status=status,
                seats=plans[code].features.seats if code else 0,
                period_start=start,
                period_end=end,
                anchor_day=start.day if start else None,
                rollover_period_start=start if status == "active" else None,
            )
        )

    for name in ("plan_type", "is_active", "credits_remaining", "credits_total"):
        conn.exec_driver_sql("ALTER TABLE subscriptions DROP COLUMN " + name)
    for index in table.indexes:
        index.create(conn, checkfirst=True)


def migrate_admin_billing(conn: Connection) -> None:
    inspector = inspect(conn)
    if "admin_managed" not in {c["name"] for c in inspector.get_columns("plans")}:
        conn.exec_driver_sql("ALTER TABLE plans ADD COLUMN admin_managed BOOLEAN NOT NULL DEFAULT FALSE")

    table = TokenLedger.__table__
    checks = inspector.get_check_constraints(table.name)
    name = "ck_token_ledger_reason_delta"
    if any(check["name"] == name for check in checks):
        return
    if conn.dialect.name == "postgresql":
        old = next(check["name"] for check in checks if "reason" in check["sqltext"])
        quoted = conn.dialect.identifier_preparer.quote(old)
        conn.exec_driver_sql(f"ALTER TABLE token_ledger DROP CONSTRAINT {quoted}")
        constraint = next(c for c in table.constraints if c.name == name)
        conn.exec_driver_sql(f"ALTER TABLE token_ledger ADD CONSTRAINT {name} CHECK ({constraint.sqltext})")
    else:
        # SQLite cannot alter a CHECK. Keep every posting, including IDs used by refunds.
        conn.exec_driver_sql("CREATE TEMP TABLE phase23_ledger AS SELECT * FROM token_ledger")
        table.drop(conn)
        table.create(conn)
        columns = ", ".join(table.columns.keys())
        conn.exec_driver_sql(f"INSERT INTO token_ledger ({columns}) SELECT {columns} FROM phase23_ledger")
        conn.exec_driver_sql("DROP TABLE phase23_ledger")


def initialize_schema(conn: Connection, plans_path: Path) -> None:
    """One transaction covers DDL, seed and backfill, including concurrent worker startup."""
    from backend.db.session import Base

    if conn.dialect.name == "sqlite":
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    elif conn.dialect.name == "postgresql":
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('kotodama-billing-schema'))"))
    Base.metadata.create_all(conn)
    migrate_admin_billing(conn)
    migrate_subscriptions(conn, seed_plans(conn, plans_path))


if __name__ == "__main__":
    import asyncio

    from backend.core.config import get_settings
    from backend.db.session import close_db, get_db_session

    async def migrate():
        try:
            async with get_db_session() as session:
                connection = await session.connection()
                await connection.run_sync(initialize_schema, get_settings().billing_plans_path)
        finally:
            await close_db()

    asyncio.run(migrate())
