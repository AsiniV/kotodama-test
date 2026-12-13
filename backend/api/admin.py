"""Administrative account, billing and generation operations."""
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy import select, update

from backend.api.auth import Database, PublicUser, require_admin
from backend.api.billing import TokenType
from backend.api.generation import RunDetail, RunSummary, get_generation_status, get_run, list_runs
from backend.db.billing import PlanConfig
from backend.models.schemas import Plan, Project, ProjectTokenReservation, Subscription, User
from backend.schemas.api_schemas import ProjectStatusResponse
from backend.services.billing_service import get_billing_service

router = APIRouter(dependencies=[Depends(require_admin)])
RecordId = Annotated[int, Path(ge=1, le=2**31 - 1)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]
PlanCode = Literal["premium", "diamond"]
RequestKey = Annotated[str, Field(min_length=1, max_length=128, pattern=r"\S")]


class AdminUser(PublicUser):
    is_active: bool


class UserChanges(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # PATCH applies only fields explicitly supplied by the administrator.
    is_superuser: StrictBool = False
    is_active: StrictBool = True


class CatalogPlan(PlanConfig):
    code: PlanCode


class SubscriptionView(BaseModel):
    id: int
    user_id: int
    plan_code: str | None
    status: str
    period_start: datetime | None
    period_end: datetime | None
    seats: int


class ChangePlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_code: PlanCode
    idempotency_key: RequestKey


class AdjustCredits(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_type: TokenType
    delta: Annotated[int, Field(strict=True, ge=-(2**31), le=2**31 - 1)]
    idempotency_key: RequestKey


class AdjustmentReceipt(BaseModel):
    ledger_id: int
    user_id: int
    token_type: TokenType
    delta: int
    reason: Literal["admin_adjust"]


class SubscriptionReceipt(BaseModel):
    purchase_id: int
    user_id: int
    plan_code: PlanCode


class GenerationSummary(BaseModel):
    project_id: str
    user_id: int | None
    name: str
    project_status: str | None
    operation_id: str | None
    token_type: TokenType | None


async def target_user(user_id: RecordId, db: Database) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    return user


TargetUser = Annotated[User, Depends(target_user)]


@router.get("/users", response_model=list[AdminUser])
async def list_users(db: Database, limit: Limit = 50, offset: Offset = 0):
    return (await db.scalars(select(User).order_by(User.id).limit(limit).offset(offset))).all()


@router.patch("/users/{user_id}", response_model=AdminUser)
async def update_user(data: UserChanges, user: TargetUser, db: Database):
    changes = data.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(422, "Supply is_superuser or is_active")
    for field, value in changes.items():
        setattr(user, field, value)
    await db.flush()
    return user


@router.get("/plans", response_model=list[CatalogPlan])
async def list_plans(db: Database):
    return (await db.scalars(select(Plan).order_by(Plan.price_cents, Plan.code))).all()


@router.put("/plans/{code}", response_model=CatalogPlan)
async def replace_plan(code: PlanCode, data: PlanConfig, db: Database):
    """Replace the catalog terms used for future grants and purchases."""
    plan = await db.scalar(
        update(Plan).where(Plan.code == code).values(**data.model_dump(), admin_managed=True).returning(Plan)
    )
    if plan is None:
        raise HTTPException(404, "Plan not found")
    return plan


@router.get("/subscriptions", response_model=list[SubscriptionView])
async def list_subscriptions(db: Database, limit: Limit = 50, offset: Offset = 0):
    return (await db.scalars(select(Subscription).order_by(Subscription.id.desc()).limit(limit).offset(offset))).all()


@router.post("/users/{user_id}/subscription", response_model=SubscriptionReceipt)
async def change_subscription(data: ChangePlan, user: TargetUser):
    """Start or switch a paid period using the ordinary billing and grant rules."""
    try:
        purchase = await get_billing_service().change_plan(user.id, data.plan_code, f"admin:{data.idempotency_key}")
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"purchase_id": purchase.id, "plan_code": purchase.plan_code, "user_id": purchase.user_id}


@router.delete("/subscriptions/{subscription_id}", status_code=204)
async def deactivate_subscription(subscription_id: RecordId, db: Database):
    user_id = await db.scalar(select(Subscription.user_id).where(Subscription.id == subscription_id))
    if user_id is None:
        raise HTTPException(404, "Subscription not found")
    async with get_billing_service().account_transaction(user_id) as locked:
        await locked.execute(update(Subscription).where(
            Subscription.id == subscription_id, Subscription.status == "active",
        ).values(status="inactive"))
    return Response(status_code=204)


@router.post("/users/{user_id}/credits/adjust", response_model=AdjustmentReceipt)
async def adjust_credits(data: AdjustCredits, user: TargetUser, admin: Annotated[User, Depends(require_admin)]):
    if data.delta == 0:
        raise HTTPException(422, "Credit adjustment must be nonzero")
    try:
        entry = await get_billing_service().adjust_credits(
            user.id, data.token_type, data.delta, admin.id, data.idempotency_key,
        )
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ledger_id": entry.id, "user_id": entry.user_id, "token_type": entry.token_type,
            "delta": entry.delta, "reason": entry.reason}


def generation_rows():
    return select(
        Project.id.label("project_id"), Project.user_id, Project.name, Project.status.label("project_status"),
        ProjectTokenReservation.operation_id, ProjectTokenReservation.token_type,
    ).outerjoin(ProjectTokenReservation, ProjectTokenReservation.project_id == Project.id)


@router.get("/generations", response_model=list[GenerationSummary])
async def list_generations(db: Database, limit: Limit = 50, offset: Offset = 0):
    """List the latest project state and any in-flight generation or edit."""
    query = generation_rows().order_by(Project.created_at.desc(), Project.id).limit(limit).offset(offset)
    return (await db.execute(query)).mappings().all()


@router.get("/queue", response_model=list[GenerationSummary])
async def generation_queue(db: Database, limit: Limit = 50, offset: Offset = 0):
    """Admitted generation and edit runs that still hold a reservation."""
    query = generation_rows().where(ProjectTokenReservation.operation_id.is_not(None))
    return (await db.execute(query.order_by(Project.id).limit(limit).offset(offset))).mappings().all()


router.add_api_route("/generations/{project_id}/status", get_generation_status, methods=["GET"],
                     response_model=ProjectStatusResponse, response_model_exclude_unset=True)
router.add_api_route("/generations/{project_id}/runs", list_runs, methods=["GET"], response_model=list[RunSummary])
router.add_api_route("/generations/{project_id}/runs/{run_id}", get_run, methods=["GET"], response_model=RunDetail)
