"""Database-backed access checks shared by the project and lore routes."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException
from sqlalchemy import select

from backend.api.auth import Database, get_current_user
from backend.core import paths
from backend.models.schemas import LoreCollection, Project, User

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
