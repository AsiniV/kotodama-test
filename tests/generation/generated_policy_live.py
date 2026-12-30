"""Opt-in S03. Same HTTP/worker/graph cases with disposable PostgreSQL and real checkpoints."""

from tests.generation import durable_generation_live as postgres
from tests.generation import test_generated_policy as cases

pytestmark = postgres.pytestmark
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
prepare_generation = postgres.prepare_generation
api = cases.api
admit = cases.admit
test_hidden_translation = cases.test_hidden_translation_never_renders
test_battle_and_romance = cases.test_battle_and_romance
test_edit_retry = cases.test_edit_retry_never_commits_or_debits
test_interrupted_translation = cases.test_interrupted_translation
