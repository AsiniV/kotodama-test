"""
API routes for Lore/RAG management.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from typing import List
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.api.auth import Database
from backend.api.content import require_standard
from backend.api.ownership import CurrentUser, OwnedCollection, visible_collections
from backend.models import schemas as models

from backend.services.lore_rag_service import get_lore_rag_service
from backend.schemas.api_schemas import (
    LoreCollectionCreate, LoreCollection,
    LoreEntryCreate, LoreEntry,
)

router = APIRouter()


class LoreSearchRequest(BaseModel):
    """Search query for lore collection."""
    query: str
    limit: int = 5


class LoreSearchResult(BaseModel):
    """Search result with similarity score."""
    entry_id: int
    name: str
    content: str
    entry_type: str
    similarity_score: float


@router.post("/collections", response_model=dict)
async def create_collection(collection: LoreCollectionCreate, user: CurrentUser, db: Database):
    await require_standard(collection.model_dump())
    row = models.LoreCollection(user_id=user.id, **collection.model_dump())
    db.add(row)
    await db.flush()
    return {"success": True, "message": "Lore collection created", "collection_id": row.id}


@router.get("/collections", response_model=List[LoreCollection])
async def list_collections(user: CurrentUser, db: Database):
    query = visible_collections(user).options(selectinload(models.LoreCollection.entries))
    return (await db.scalars(query.order_by(models.LoreCollection.id))).all()


@router.get("/collections/{collection_id}", response_model=LoreCollection)
async def get_collection(collection: OwnedCollection, db: Database):
    await db.refresh(collection, ["entries"])
    return collection


@router.delete("/collections/{collection_id}")
async def delete_collection(collection: OwnedCollection, db: Database):
    await db.delete(collection)
    return {"success": True, "message": f"Collection {collection.id} deleted"}


@router.post("/collections/{collection_id}/entries", response_model=LoreEntry)
async def add_entry(collection: OwnedCollection, entry: LoreEntryCreate, db: Database):
    await require_standard(entry.model_dump())
    row = models.LoreEntry(lore_collection_id=collection.id, entry_metadata=entry.metadata,
                           **entry.model_dump(exclude={"metadata"}))
    db.add(row)
    await db.flush()
    return row


@router.get("/collections/{collection_id}/entries", response_model=List[LoreEntry])
async def list_entries(collection: OwnedCollection, db: Database):
    query = select(models.LoreEntry).where(models.LoreEntry.lore_collection_id == collection.id)
    return (await db.scalars(query.order_by(models.LoreEntry.id))).all()


@router.delete("/collections/{collection_id}/entries/{entry_id}")
async def delete_entry(collection: OwnedCollection, entry_id: int, db: Database):
    if not 1 <= entry_id <= 2**31 - 1:
        raise HTTPException(404, "Entry not found")
    entry = await db.scalar(select(models.LoreEntry).where(
        models.LoreEntry.id == entry_id, models.LoreEntry.lore_collection_id == collection.id
    ))
    if entry is None:
        raise HTTPException(404, "Entry not found")
    await db.delete(entry)
    return {"success": True, "message": f"Entry {entry_id} deleted"}


@router.post("/collections/{collection_id}/search", response_model=List[LoreSearchResult])
async def search_collection(collection: OwnedCollection, request: LoreSearchRequest):
    """
    Search within a lore collection using semantic similarity.
    
    Uses PGVector to find entries most similar to the query.
    """
    await require_standard(request.model_dump())
    matches = await get_lore_rag_service().search_entries(collection.id, request.query, request.limit)
    return [
        LoreSearchResult(entry_id=entry.id, name=entry.name, content=entry.content,
                         entry_type=entry.entry_type, similarity_score=score)
        for score, entry in matches
    ]


@router.post("/vectorize/{collection_id}")
async def vectorize_collection(collection: OwnedCollection):
    """
    Trigger vectorization of all entries in a collection.
    
    This is called when a collection is updated or after bulk import.
    """
    # TODO: Implement async vectorization job
    return {
        "success": True,
        "message": f"Vectorization started for collection {collection.id}",
        "status": "processing"
    }
