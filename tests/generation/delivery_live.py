"""Private PostgreSQL repeat, including a real restore into a fresh database."""

import subprocess
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from backend.core import paths
from backend.db import session
from backend.services import delivery, release_policy
from tests.generation import durable_generation_live as postgres
from tests.generation import test_delivery as cases
from tests.generation import test_ir3_module_rollback as rollback

pytestmark = postgres.pytestmark
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
prepare_generation = postgres.prepare_generation
player = cases.player
host = cases.host
golden_root, golden_game = cases.golden_root, cases.golden_game
test_recheck = cases.test_private_recheck_cancellation_and_retry
test_pinned = cases.test_pinned_rollback_and_save_copy
test_restore = cases.test_restore_cannot_reverse_withdrawal
test_tickets = cases.test_cookie_is_versioned_and_expires
test_transfer = cases.test_owner_changes_while_preparing_zip
test_interrupted_edit = rollback.test_cancel_and_delayed_delivery


async def test_dump_restore(player, ownership_db, postgres_dsn, bearer_for, monkeypatch, tmp_path):
    import pgserver

    assert postgres_dsn.startswith("postgresql://postgres:@/postgres?host=/")
    binaries = Path(pgserver.__file__).parent / "pginstall/bin"
    http, pid = player
    cases.preview.publish(paths.project_exports(pid, 1) / str(uuid4()))
    endpoint = f"{cases.GEN}/{pid}/preview"
    headers = bearer_for(1)
    url = (await http.post(endpoint, headers=headers)).json()["preview_url"]
    assert (await http.get(url)).status_code == 200
    backup = tmp_path / "private.dump"
    subprocess.run([binaries / "pg_dump", "-Fc", "-f", backup, postgres_dsn], check=True)
    delivery.revoke(release_policy.snapshot(paths.godot_project_path(pid)))
    async with ownership_db.kw["bind"].connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        await conn.execute(text("CREATE DATABASE restored"))
    dsn = postgres_dsn.replace("/postgres?", "/restored?")
    subprocess.run([binaries / "pg_restore", "-e", "-d", dsn, backup], check=True)
    restored = create_async_engine(dsn.replace("postgresql:", "postgresql+asyncpg:"))
    try:
        monkeypatch.setattr(session, "AsyncSessionLocal", async_sessionmaker(restored, expire_on_commit=False))
        async with restored.connect() as conn:
            assert await conn.scalar(text("SELECT count(*) FROM projects")) == 1
        assert (await http.post(endpoint, headers=headers)).status_code == 501
        assert (await http.get(url)).status_code == 404
        assert (await http.get(f"{cases.GEN}/{pid}/download", headers=headers)).status_code == 501
    finally:
        await restored.dispose()
