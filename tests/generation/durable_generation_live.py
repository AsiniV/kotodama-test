"""Repeat the HTTP acceptance suite on disposable PostgreSQL + pgvector servers."""
import os
from contextlib import AsyncExitStack
from importlib.util import find_spec
from tempfile import TemporaryDirectory

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.core.config import get_settings
from backend.db import session
from backend.db.billing import initialize_schema
from backend.models.schemas import User
from tests.generation.test_durable_generation import (  # noqa: F401
    admit, api, test_admission_rolls_back_together, test_crash_in_setup_preserves_run_and_queue_clock,
    test_expired_edit_resumes_checkpoint_and_fences_old_playtest,
    test_new_app_recovers_accepted_prompt_without_another_request, test_old_success_cannot_publish_after_new_owner_finishes,
    test_one_of_two_workers_wins_and_renews, test_restart_after_graph_end_does_not_repeat_playtest,
)
from tests.generation.test_reservation_recovery import (  # noqa: F401
    test_conflicting_posting_is_retained_and_does_not_block_other_runs,
    test_edit_refund_only_reverses_the_current_operation,
    test_parallel_recovery_of_terminal_run,
    test_queued_live_and_expired_holds_remain_claimable,
    test_refund_wins_over_a_successful_checkpoint,
    test_startup_releases_legacy_hold_without_guessing_a_charge,
)
from tests.generation.test_run_history import (  # noqa: F401
    test_aborted_edit_does_not_rotate_history,
    test_generation_two_edits_and_late_event,
    test_history_is_project_scoped_even_for_admin,
    test_legacy_snapshot_survives_edit_without_invented_events,
    test_reconciled_edit_remains_a_failure_without_synthetic_events,
)

pytestmark = pytest.mark.skipif(
    os.name != "posix" or os.geteuid() == 0 or find_spec("pgserver") is None,
    reason="Install optional pgserver==0.1.4 and run as a regular Unix user for private PostgreSQL sockets",
)


@pytest.fixture
def postgres_dsn():
    """Use a fresh cluster per test. Never connect to the application's database."""
    import pgserver

    with TemporaryDirectory() as directory, pgserver.get_server(directory) as server:
        yield server.get_uri()


@pytest.fixture
async def ownership_db(monkeypatch, web_cli, postgres_dsn):
    engine = create_async_engine(postgres_dsn.replace("postgresql:", "postgresql+asyncpg:"))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION vector"))
            await conn.run_sync(initialize_schema, get_settings().billing_plans_path)
        async with factory.begin() as db:
            for i, name in enumerate(("alice", "bob", "admin"), 1):
                db.add(User(id=i, email=f"{name}@example.org", username=name, hashed_password="unused",
                            is_superuser=name == "admin"))
        monkeypatch.setattr(session, "AsyncSessionLocal", factory)
        yield factory
    finally:
        await engine.dispose()


@pytest.fixture
async def prepare_generation(prepare_generation, postgres_dsn):
    """Give each graph an independent connection to the same checkpoint store."""
    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

    async with AsyncExitStack() as stack:
        connections = []
        for _ in range(3):  # Generation and two independent edits.
            saver = await stack.enter_async_context(AsyncPostgresSaver.from_conn_string(postgres_dsn))
            await saver.setup()
            connections.append(saver)

        def prepare(*args, **kwargs):
            graph = prepare_generation(*args, **kwargs)
            graph._checkpointer_override = connections.pop()
            return graph

        yield prepare
