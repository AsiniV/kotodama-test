"""Settle stub orchestrator results through the generation worker and SQLite ledger."""
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import BackgroundTasks
from sqlalchemy import select

from backend.api import generation
from backend.models.schemas import Project, ProjectTokenReservation, TokenLedger, User
from backend.schemas.agent_schemas import PlaytestReport, QAReport, WizardInput
from backend.services import orchestration
from backend.services.billing_service import BillingService


def outcome(attempt, passed=True, qa_passed=True):
    return {
        "success": passed,
        "attempt_number": attempt,
        "playtest_report": PlaytestReport(success=passed, stability_score=90 if passed else 0),
        "qa_report": QAReport(passed=qa_passed, errors=[], warnings=[], files_checked=1, signals_verified=0),
    }


@pytest.fixture
async def queued(ownership_db, memory_progress, monkeypatch):
    billing = BillingService()
    await billing.change_plan(1, "premium", "signup")
    run = AsyncMock()
    monkeypatch.setattr(generation, "get_orchestrator", lambda: Mock(run_generation=run))
    wizard = WizardInput(
        project_name="Lantern", text_description="A puzzle", genre="puzzle",
        perspective="top_down", art_style="pixel", scale="small", setting="forest",
    )
    tasks = BackgroundTasks()
    async with ownership_db() as db:
        response = await generation.start_generation(wizard, tasks, await db.get(User, 1), db)
    return tasks, run, response.project_id, wizard, billing


@pytest.mark.parametrize(("attempt", "passed", "remaining"), [
    (1, True, 1), (2, True, 1), (1, False, 2), (2, False, 2),
])
async def test_two_attempt_outcomes_and_replayed_worker(queued, ownership_db, attempt, passed, remaining):
    tasks, run, pid, _, billing = queued
    run.return_value = outcome(attempt, passed)
    for _ in range(2):
        await tasks()  # Redelivery of the same admitted operation.
        assert await billing.get_balance(1) == {"generation": remaining, "edit": 4}
        async with ownership_db() as db:
            assert (await db.get(Project, pid)).status == ("ready" if passed else "failed")
            assert await db.get(ProjectTokenReservation, pid) is None
            entries = (await db.execute(select(TokenLedger.ref_id, TokenLedger.delta)
                                        .where(TokenLedger.project_id == pid))).all()
            assert entries == ([(pid, -1)] if passed else [])


@pytest.mark.parametrize(("limit", "remaining"), [(2, 1), (3, 2)])
async def test_settlement_follows_qa_retry_limit(queued, monkeypatch, limit, remaining):
    # A worker claims success on attempt two despite a QA objection. The graph
    # accepts it only at the limit. Moving the limit must also move billing.
    tasks, run, _, _, billing = queued
    monkeypatch.setattr(orchestration, "MAX_ATTEMPTS", limit)
    run.return_value = outcome(2, qa_passed=False)
    await tasks()
    assert (await billing.get_balance(1))["generation"] == remaining


async def test_edit_replay_uses_its_reservation_key(queued, ownership_db):
    create, run, pid, wizard, billing = queued
    run.return_value = outcome(1)
    await create()
    edits = []
    for remaining in (3, 2):
        tasks = BackgroundTasks()
        async with ownership_db() as db:
            await generation.edit_project(pid, wizard, tasks, await db.get(User, 1), db)
            edits.append((await db.get(ProjectTokenReservation, pid)).operation_id)
        run.return_value = outcome(2)
        await tasks()
        await tasks()
        assert await billing.get_balance(1) == {"generation": 1, "edit": remaining}
    async with ownership_db() as db:
        receipts = (await db.scalars(select(TokenLedger.ref_id).where(
            TokenLedger.project_id == pid, TokenLedger.token_type == "edit"
        ).order_by(TokenLedger.id))).all()
    assert receipts == edits and edits[0] != edits[1]


async def test_late_playtest_refunds_once_even_if_old_success_is_replayed(queued, ownership_db):
    tasks, run, pid, _, billing = queued
    # A previous debit can still exist when a reserved operation is recovered.
    # A closed job, however, must never grant a new lease on redelivery.
    key = dict(user_id=1, token="generation", project_id=pid, operation_id=pid)
    assert await orchestration.settle_run(outcome(2), billing, **key)
    assert (await billing.get_balance(1))["generation"] == 1
    for passed in (False, False, True):
        run.return_value = outcome(2, passed)
        await tasks()
        assert (await billing.get_balance(1))["generation"] == 2
    run.assert_awaited_once()
    assert not await orchestration.settle_run(outcome(2, False), billing, **key)
    with pytest.raises(RuntimeError, match="Could not settle"):
        await orchestration.settle_run(outcome(2), billing, **key)
    assert (await billing.get_balance(1))["generation"] == 2
    async with ownership_db() as db:
        assert (await db.get(Project, pid)).status == "failed"
        ledger = (await db.execute(select(TokenLedger.reason, TokenLedger.delta)
                                   .where(TokenLedger.project_id == pid).order_by(TokenLedger.id))).all()
        assert ledger == [("consume", -1), ("refund", 1)]
