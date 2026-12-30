"""Repeat the S04 worker and settlement cases against a private PostgreSQL server."""

from tests.generation import durable_generation_live as postgres
from tests.generation import test_media_policy as cases

pytestmark = postgres.pytestmark
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
prepare_generation = postgres.prepare_generation
api = cases.api
admit = cases.admit
fresh = cases.fresh
test_no_upload = cases.test_unreviewed_audio_does_not_upload_or_debit
test_late_change = cases.test_changed_after_playtest_cannot_publish
test_interrupted = cases.test_interrupted_audio_and_retry
