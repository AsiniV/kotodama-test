"""S05 settlement and interrupted review under real PostgreSQL leases."""

from tests.generation import durable_generation_live as postgres
from tests.generation import test_release_policy as cases

pytestmark = postgres.pytestmark
postgres_dsn = postgres.postgres_dsn
ownership_db = postgres.ownership_db
prepare_generation = postgres.prepare_generation
api = cases.api
admit = cases.admit
test_no_publication = cases.test_no_evidence_no_publication
test_interrupted = cases.test_interrupted_review
