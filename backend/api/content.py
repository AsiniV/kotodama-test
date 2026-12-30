"""One local, time-bounded gate for creative text before any side effects."""

import asyncio

from fastapi import HTTPException
from sqlalchemy import select

from backend.api.auth import Database
from backend.models.schemas import LoreCollection, LoreEntry
from backend.services import content_policy

CLASSIFIER_SECONDS = 0.25


async def require_standard(*submissions: dict[str, object]) -> None:
    try:
        # Submit immediately, without copying request-local context or charging
        # first-time executor initialization to the classifier's waiting budget.
        work = asyncio.get_running_loop().run_in_executor(None, content_policy.decide, *submissions)
        result = await asyncio.wait_for(work, timeout=CLASSIFIER_SECONDS)
    except Exception:
        result = content_policy.UNAVAILABLE
    if result.decision == "allow":
        return
    message = (
        "Уточните смысл запроса, возраст и согласие участников сцены или запросите пересмотр. Токен не удержан."
        if result.decision == "review"
        else "Запрос нарушает правила Kotodama. Доступен только стандартный режим. Токен не удержан."
    )
    raise HTTPException(403, {
        "policy": content_policy.STANDARD_ONLY, "policy_version": content_policy.POLICY_VERSION,
        "decision": result.decision, "reason_code": result.reason_code, "message": message,
    })


async def check_lore(collection: LoreCollection, db: Database) -> None:
    """Recheck selected, already authorized Lore, including pre-policy records. No embeddings."""
    entries = await db.execute(
        select(LoreEntry.name, LoreEntry.content, LoreEntry.entry_metadata)
        .where(LoreEntry.lore_collection_id == collection.id)
        .limit(content_policy.MAX_FIELDS + 1)
    )
    await require_standard({
        "name": collection.name, "description": collection.description, "universe_name": collection.universe_name,
        "entries": [dict(row) for row in entries.mappings()],
    })
