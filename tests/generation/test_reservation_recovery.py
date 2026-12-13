"""Recover admitted HTTP runs using the real billing policy and a private database."""
import asyncio
import os
import signal
import sys
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from backend.api import generation
from backend.db.generation import claim
from backend.main import create_app
from backend.models.schemas import (
    GenerationJob,
    GenerationProgressRecord,
    Project,
    ProjectTokenReservation,
    ProjectWebBuild,
    TokenLedger,
)
from backend.services.billing_service import BillingService
from backend.services.generation_worker import GenerationWorker
from backend.services.reservation_recovery import reconcile_reservations
from tests.generation import test_durable_generation as durable
from tests.generation.test_durable_generation import PASS, assert_finished, expire, status

api, admit = durable.api, durable.admit


async def postings(factory, pid):
    async with factory() as db:
        return (await db.scalars(select(TokenLedger).where(
            TokenLedger.project_id == pid,
        ).order_by(TokenLedger.id))).all()


@pytest.mark.parametrize(("terminal", "before", "after"), [
    ("completed", [], [-1]),       # terminal success, interrupted before posting
    ("completed", [-1], [-1]),     # committed debit, interrupted before cleanup
    ("failed", [], []),            # failed without spending
    ("failed", [-1], [-1, 1]),     # failure requires a reversal
    ("failed", [-1, 1], [-1, 1]),  # interrupted after the reversal
    ("completed", [-1, 1], [-1, 1]),  # refund wins over replayed success
])
async def test_parallel_recovery_of_terminal_run(
    api, admit, ownership_db, prepare_generation, terminal, before, after,
):
    graph = prepare_generation()
    pid, op = await admit()
    billing = BillingService()
    # Model independently committed records from older workers. Current
    # settlement commits the job, posting and release together.
    async with ownership_db.begin() as db:
        (await db.get(GenerationJob, op)).status = terminal
    if before:
        assert await billing.consume(1, "generation", op, project_id=pid, success=True)
    if 1 in before:
        assert await billing.refund_on_failed_playtest(1, op)
    original = await postings(ownership_db, pid)
    assert [row.delta for row in original] == before

    assert sum(await asyncio.gather(*(reconcile_reservations() for _ in range(4)))) == 1
    assert await reconcile_reservations() == 0
    assert not await GenerationWorker(generation._run_and_settle).run_once(op)
    assert await graph.get_checkpoint_state("1", pid) is None
    rows = await postings(ownership_db, pid)
    assert [row.id for row in rows[:len(original)]] == [row.id for row in original]
    assert [row.delta for row in rows] == after
    if rows:
        assert (rows[0].reason, rows[0].ref_id, rows[0].idempotency_key) == ("consume", op, f"consume:1:{op}")
    if len(rows) == 2:
        assert (rows[1].reason, rows[1].idempotency_key) == ("refund", f"refund:{rows[0].id}")
    paid = after == [-1]
    result = await status(api, pid)
    assert result["status"] == ("completed" if paid else "failed")
    assert result["result"]["success"] is paid
    async with ownership_db() as db:
        assert (await db.get(GenerationJob, op)).status == result["status"]
        assert (await db.get(Project, pid)).status == ("ready" if paid else "failed")
        assert await db.get(ProjectTokenReservation, pid) is None
        assert await billing.available_tokens(db, 1, "generation") == 2 - paid
    assert await billing.get_balance(1) == {"generation": 2 - paid, "edit": 4}


@pytest.mark.parametrize("posting", ["none", "debit", "refunded"])
async def test_startup_releases_legacy_hold_without_guessing_a_charge(
    api, admit, ownership_db, prepare_generation, caplog, posting,
):
    prepare_generation()
    pid, op = await admit()
    billing = BillingService()
    async with ownership_db.begin() as db:
        for model in (GenerationJob, GenerationProgressRecord, ProjectWebBuild):
            await db.delete(await db.get(model, pid))
    if posting != "none":
        assert await billing.consume(1, "generation", op, project_id=pid, success=True)
    if posting == "refunded":
        assert await billing.refund_on_failed_playtest(1, op)
    before = await postings(ownership_db, pid)

    app = create_app()
    async with app.router.lifespan_context(app), asyncio.timeout(10):
        while True:
            async with ownership_db() as db:
                if await db.get(ProjectTokenReservation, pid) is None:
                    break
            await asyncio.sleep(0.03)
    assert f"Legacy reservation without job operation_id={op}" in caplog.text
    assert "policy=release_without_posting" in caplog.text
    assert await reconcile_reservations() == 0
    assert [r.id for r in await postings(ownership_db, pid)] == [r.id for r in before]
    assert (await status(api, pid))["status"] == ("completed" if posting == "debit" else "failed")
    assert await billing.get_balance(1) == {"generation": 2 - (posting == "debit"), "edit": 4}


async def test_edit_refund_only_reverses_the_current_operation(api, admit, ownership_db, prepare_generation):
    prepare_generation(AsyncMock(return_value=PASS))
    pid, create = await admit()
    worker = GenerationWorker(generation._run_and_settle)
    assert await worker.run_once(create)
    prepare_generation(AsyncMock(return_value=PASS))
    _, edit = await admit(f"/{pid}/edit")
    assert await worker.run_once(edit)
    assert (await status(api, pid))["status"] == "completed"
    _, failed = await admit(f"/{pid}/edit")
    billing = BillingService()
    assert await billing.consume(1, "edit", failed, project_id=pid, success=True)
    async with ownership_db.begin() as db:
        (await db.get(GenerationJob, failed)).status = "failed"
    assert await reconcile_reservations() == 1
    assert await reconcile_reservations() == 0
    entries = await postings(ownership_db, pid)
    assert [(r.ref_id, r.delta) for r in entries] == [
        (create, -1), (edit, -1), (failed, -1), (str(entries[2].id), 1),
    ]
    latest = await status(api, pid)
    assert latest["status"] == "failed"
    # A leftover hold from an older paid edit cannot replace the latest failure.
    async with ownership_db.begin() as db:
        db.add(ProjectTokenReservation(project_id=pid, user_id=1, token_type="edit", operation_id=edit))
    assert await reconcile_reservations() == 1
    assert await status(api, pid) == latest
    async with ownership_db() as db:
        assert (await db.get(Project, pid)).status == "ready"
        assert await db.get(ProjectTokenReservation, pid) is None
    assert await billing.get_balance(1) == {"generation": 1, "edit": 3}


async def test_queued_live_and_expired_holds_remain_claimable(api, admit, ownership_db, prepare_generation):
    play = AsyncMock(return_value=PASS)
    prepare_generation(play)
    pid, op = await admit()
    billing = BillingService()
    assert await reconcile_reservations() == 0
    lease = await claim(90, op)
    assert lease
    assert await reconcile_reservations() == 0
    await lease.renew(90)
    async with ownership_db() as db:
        assert await billing.available_tokens(db, 1, "generation") == 1
        assert (await db.get(GenerationJob, op)).lease_id == lease.lease_id
        assert (await db.get(ProjectTokenReservation, pid)).operation_id == op
    await expire(ownership_db, op)
    assert await reconcile_reservations() == 0
    assert not await postings(ownership_db, pid)
    assert await GenerationWorker(generation._run_and_settle).run_once()
    play.assert_awaited_once()
    await assert_finished(ownership_db, pid, op, 2)


async def test_refund_wins_over_a_successful_checkpoint(api, admit, ownership_db, prepare_generation):
    prepare_generation(AsyncMock(return_value=PASS))
    pid, op = await admit()
    billing = BillingService()
    assert await billing.consume(1, "generation", op, project_id=pid, success=True)
    assert await billing.refund_on_failed_playtest(1, op)
    assert await GenerationWorker(generation._run_and_settle).run_once(op)
    result = await status(api, pid)
    assert result["status"] == "failed" and result["result"]["success"] is False
    assert result["error_message"] == result["result"]["error_message"]
    assert await reconcile_reservations() == 0
    assert [r.delta for r in await postings(ownership_db, pid)] == [-1, 1]
    assert await billing.get_balance(1) == {"generation": 2, "edit": 4}
    async with ownership_db() as db:
        assert (await db.get(Project, pid)).status == "failed"
        assert await db.get(ProjectTokenReservation, pid) is None


async def test_conflicting_posting_is_retained_and_does_not_block_other_runs(
    api, admit, ownership_db, caplog,
):
    pid, op = await admit()
    other, other_op = await admit()
    billing = BillingService()
    assert await billing.consume(1, "edit", op, project_id=other, success=True)
    async with ownership_db.begin() as db:
        for run in (op, other_op):
            (await db.get(GenerationJob, run)).status = "failed"
    assert await reconcile_reservations() == 1
    assert f"Reservation retained for review operation_id={op}" in caplog.text
    async with ownership_db() as db:
        assert (await db.get(ProjectTokenReservation, pid)).operation_id == op
        assert await db.get(ProjectTokenReservation, other) is None
    assert await billing.get_balance(1) == {"generation": 2, "edit": 3}


@pytest.mark.skipif(os.name != "posix", reason="SIGKILL and Unix signal exit codes require POSIX")
@pytest.mark.parametrize("window", ["before_debit", "after_debit", "after_refund"])
async def test_sigkill_then_restart(api, admit, ownership_db, prepare_generation, tmp_path, window):
    """Interrupt the real transaction, then start a fresh API poller on the same files."""
    prepare_generation()
    pid, op = await admit()
    billing = BillingService()
    refund = window == "after_refund"
    if refund:
        assert await billing.consume(1, "generation", op, project_id=pid, success=True)
    marker = tmp_path / "in-transaction"
    log = tmp_path / "worker.log"

    async def launch(mode):
        with log.open("ab") as output:
            return await asyncio.create_subprocess_exec(
                sys.executable, "-m", "pytest", "tests/generation/reservation_worker.py",
                "-q", "-s", "-p", "no:libtmux",
                env={**os.environ, "DEBUG": "false", "DATABASE_URL": str(ownership_db.kw["bind"].url),
                     "RECOVERY_TEST_DIR": str(tmp_path), "RECOVERY_MODE": mode, "RECOVERY_OP": op,
                     "RECOVERY_WINDOW": window},
                stdout=output, stderr=output,
            )

    child = await launch("interrupt")
    try:
        async with asyncio.timeout(45):
            while not marker.exists() or marker.read_text() != op:
                assert child.returncode is None, log.read_text()
                await asyncio.sleep(0.03)
    finally:
        if child.returncode is None:
            child.kill()
        await child.wait()
    assert child.returncode == -signal.SIGKILL
    assert marker.read_text() == op
    assert [r.delta for r in await postings(ownership_db, pid)] == ([-1] if refund else [])
    assert (await status(api, pid))["status"] == "running"
    assert await billing.get_balance(1) == {"generation": 1 if refund else 2, "edit": 4}
    async with ownership_db() as db:
        assert (await db.get(GenerationJob, op)).checkpoint
        assert (await db.get(ProjectTokenReservation, pid)).operation_id == op
    await expire(ownership_db, op)
    fresh = await launch("restart")
    try:
        assert await asyncio.wait_for(fresh.wait(), 45) == 0, log.read_text()
    finally:
        if fresh.returncode is None:
            fresh.kill()
            await fresh.wait()
    result = await status(api, pid)
    assert result["status"] == ("failed" if refund else "completed")
    assert result["result"]["success"] is not refund
    if refund:
        async with ownership_db() as db:
            job = await db.get(GenerationJob, op)
            assert job.status == "failed" and job.attempts == 2
            assert (await db.get(Project, pid)).status == "failed"
            assert await db.get(ProjectTokenReservation, pid) is None
        debit, reversal = await postings(ownership_db, pid)
        assert (debit.ref_id, debit.delta) == (op, -1)
        assert (reversal.idempotency_key, reversal.delta) == (f"refund:{debit.id}", 1)
    else:
        await assert_finished(ownership_db, pid, op, 2)
    assert await billing.get_balance(1) == {"generation": 2 if refund else 1, "edit": 4}
    assert await reconcile_reservations() == 0
