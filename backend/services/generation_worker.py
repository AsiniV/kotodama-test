"""The application polls durable jobs even when no HTTP request is in flight."""
import asyncio
import logging
from collections.abc import Awaitable, Callable

from backend.db.generation import Lease, LeaseLost, claim
from backend.services.reservation_recovery import reconcile_reservations

logger = logging.getLogger(__name__)


class GenerationWorker:
    def __init__(self, execute: Callable[[Lease], Awaitable[None]], *, lease_seconds: float = 90):
        self.execute = execute
        self.lease_seconds = lease_seconds

    async def _heartbeat(self, lease: Lease) -> None:
        while True:
            await asyncio.sleep(self.lease_seconds / 3)
            try:
                await lease.renew(self.lease_seconds)
            except LeaseLost:
                return
            except Exception:
                # A transient outage may recover before expiry. All writes still
                # require an unexpired lease, even when nobody has reclaimed it.
                logger.exception("Could not renew %s", lease.operation_id)

    async def run_once(self, operation_id: str | None = None) -> bool:
        lease = await claim(self.lease_seconds, operation_id)
        if not lease:
            return False
        heartbeat = asyncio.create_task(self._heartbeat(lease))
        try:
            await self.execute(lease)
        except LeaseLost:
            logger.info("Discarding expired generation attempt %s", lease.lease_id)
        finally:
            heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)
        return True

    async def serve(self) -> None:
        loop = asyncio.get_running_loop()
        next_recovery = 0
        while True:
            if loop.time() >= next_recovery:
                try:
                    await reconcile_reservations()
                except Exception:
                    logger.exception("Could not scan generation reservations")
                next_recovery = loop.time() + 60
            try:
                if await self.run_once():
                    continue
            except Exception:
                logger.exception("Generation worker interrupted, retrying after poll interval")
            await asyncio.sleep(2)
