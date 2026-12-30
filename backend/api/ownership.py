"""Database-backed access checks shared by the project and lore routes."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select

from backend.api.auth import Database, get_current_user
from backend.core import paths
from backend.models.schemas import LoreCollection, ModuleRollback, Project, ProjectWebBuild, User
from backend.services import delivery, generated_policy
from backend.services.web_build import save_key

CurrentUser = Annotated[User, Depends(get_current_user)]


async def project_owner_id(project_id: str, user: CurrentUser, db: Database) -> int | None:
    """Return the authorized owner's ID before reading progress or artifacts."""
    try:
        if str(UUID(project_id)) != project_id:
            raise ValueError
    except ValueError:
        raise HTTPException(404, "Project not found") from None
    query = select(Project.user_id).where(Project.id == project_id)
    if not user.is_superuser:
        query = query.where(Project.user_id == user.id)
    project = (await db.execute(query)).one_or_none()
    if project is not None:
        return project.user_id
    # Before phase 6 generation created UUID workspaces without a Project row.
    # Only an administrator can recover one of those unassigned games.
    if user.is_superuser:
        game = paths.godot_project_path(project_id)
        if game.resolve() == game and game.is_dir():
            return None
    raise HTTPException(404, "Project not found")


ProjectOwner = Annotated[int | None, Depends(project_owner_id)]


def visible_collections(user: User):
    query = select(LoreCollection)
    if not user.is_superuser:
        query = query.where(LoreCollection.user_id == user.id)
    return query


async def get_collection(collection_id: int, user: CurrentUser, db: Database) -> LoreCollection:
    if not 1 <= collection_id <= 2**31 - 1:
        raise HTTPException(404, "Collection not found")
    collection = await db.scalar(visible_collections(user).where(LoreCollection.id == collection_id))
    if collection is None:
        raise HTTPException(404, "Collection not found")
    return collection


OwnedCollection = Annotated[LoreCollection, Depends(get_collection)]


def require_grant(project: str, owner: int, run: str | None) -> delivery.Grant:
    try:
        return delivery.require(project, owner, run)
    except generated_policy.ContentHoldError as exc:
        raise HTTPException(403, str(exc)) from None


async def confirm_delivery(db: Database, grant: delivery.Grant, job: str | None = None) -> None:
    """Re-read scalar DB state after slow work, bypassing the session's cached ORM objects."""
    web, pin = ProjectWebBuild, ModuleRollback
    statement = (
        select(Project.id, web.run_id, web.job_id, web.status, pin.run_id.label("prior"),
               pin.job_id.label("prior_job"), pin.active_job_id, pin.edit_id, pin.save_version, pin.data_key)
        .join(User, User.id == Project.user_id)
        .outerjoin(web, web.project_id == Project.id)
        .outerjoin(pin, pin.project_id == Project.id)
        .where(Project.id == grant.project, User.id == grant.owner, User.is_active.is_(True))
    )
    row = (await db.execute(statement)).one_or_none()
    if row is None:
        raise HTTPException(404, "Project not found")
    if grant.run is None:
        valid = row.run_id is None
    else:
        valid = row.run_id == grant.run and row.status in {"ready", "failed", "exporting"}
        if job:
            valid = valid and row.status == "ready" and row.job_id == job
        if row.edit_id == row.run_id and row.save_version == 2 and row.data_key == save_key(grant.project):
            if grant.run == row.prior:
                valid = not job or job == row.prior_job
            elif grant.run == row.edit_id and row.status in {"exporting", "failed"} and row.active_job_id:
                valid = not job or job == row.active_job_id
    if not valid or grant != require_grant(grant.project, grant.owner, grant.run):
        raise HTTPException(404, "Build not found")
