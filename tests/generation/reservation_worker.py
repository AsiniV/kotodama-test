"""Child pytest process so both worker instances use the normal offline graph fixtures."""
import asyncio
import os
import threading
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event

from backend.core import paths
from backend.db import session
from backend.main import create_app
from backend.models.schemas import ProjectWebBuild
from backend.schemas.agent_schemas import PlaytestReport


@pytest.mark.skipif("RECOVERY_TEST_DIR" not in os.environ, reason="Launched by the private SIGKILL test only")
async def test_temporary_worker(prepare_generation, offline_audio, web_cli, monkeypatch):
    root = Path(os.environ["RECOVERY_TEST_DIR"])
    op = os.environ["RECOVERY_OP"]
    window = os.environ["RECOVERY_WINDOW"]
    refund = window == "after_refund"
    play = AsyncMock(return_value=PlaytestReport(success=not refund, stability_score=0 if refund else 95))
    prepare_generation(play, retry=refund)
    monkeypatch.setattr(paths, "workspace_root", lambda: root / "workspaces")
    factory = session._get_session_factory()
    engine = factory.kw["bind"]
    assert str(engine.url) == f"sqlite+aiosqlite:///{root / 'ownership.db'}"
    if os.environ["RECOVERY_MODE"] == "interrupt":
        boundary = "before_cursor_execute" if window == "before_debit" else "after_cursor_execute"

        @event.listens_for(engine.sync_engine, boundary)
        def stop_at_insert(conn, cursor, statement, parameters, context, many):
            if statement.startswith("INSERT INTO token_ledger "):
                assert conn.in_transaction()
                deltas = conn.exec_driver_sql(
                    "SELECT delta FROM token_ledger WHERE project_id IS NOT NULL ORDER BY id"
                ).scalars().all()
                assert deltas == {"before_debit": [], "after_debit": [-1], "after_refund": [-1, 1]}[window]
                assert conn.exec_driver_sql("SELECT count(*) FROM project_token_reservations").scalar() == 1
                assert play.await_count == (2 if refund else 1)
                (root / "in-transaction").write_text(op)
                threading.Event().wait(60)
                raise AssertionError("Parent failed to kill the worker")

    app = create_app()
    async with app.router.lifespan_context(app), asyncio.timeout(30):
        while True:
            async with factory() as db:
                if (await db.get(ProjectWebBuild, op)).status == ("blocked" if refund else "ready"):
                    break
            await asyncio.sleep(0.03)
    play.assert_not_awaited()  # The fresh process must resume at the completed checkpoint.
