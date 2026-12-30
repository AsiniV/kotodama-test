"""Loopback only. No configured MinIO credentials, buckets, account or data are used."""

import asyncio
import secrets
import shutil
import socket
import subprocess
from datetime import timedelta
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

import pytest
from minio import Minio

from backend.core import paths
from backend.services import delivery, release_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.minio_service import MinIOService
from tests import test_preview_serving as preview


def read_status(url):
    # Avoid logging URLs with credentials. Don't send even test traffic through a proxy.
    try:
        with build_opener(ProxyHandler({})).open(url, timeout=2) as response:
            return response.status
    except HTTPError as exc:
        return exc.code
    except URLError:
        return None


@pytest.mark.skipif(not shutil.which("minio"), reason="Requires a local MinIO server binary")
async def test_old_object_expiry(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path / "workspace")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        endpoint = f"127.0.0.1:{sock.getsockname()[1]}"
    access, secret = secrets.token_hex(12), secrets.token_hex(24)
    server = subprocess.Popen(
        [shutil.which("minio"), "server", "--quiet", "--address", endpoint, str(tmp_path / "data")],
        env={"HOME": str(tmp_path), "MINIO_BROWSER": "off", "MINIO_ROOT_USER": access,
             "MINIO_ROOT_PASSWORD": secret, "MINIO_UPDATE": "off"},
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(30):
            while read_status(f"http://{endpoint}/minio/health/ready") != 200:
                assert server.poll() is None
                await asyncio.sleep(.2)
        storage = MinIOService()
        storage.assets_bucket, storage.builds_bucket = "private-assets", "private-builds"
        storage._client = Minio(endpoint, access_key=access, secret_key=secret, secure=False)
        storage._initialize_buckets()
        pid = str(uuid4())
        entry = preview.publish(paths.project_exports(pid, 1) / str(uuid4()))
        grant = delivery.require(pid, 1, None)
        stored = await storage.upload_build(entry, pid, grant=grant)
        assert await storage.upload_build(entry, pid, grant=grant) != stored
        key = stored.removeprefix(f"minio://{storage.builds_bucket}/")
        assert read_status(f"http://{endpoint}/{storage.builds_bucket}/{key}") == 403
        # Emulate an older independent signer, strictly inside this disposable network.
        old = storage.client.presigned_get_object(storage.builds_bucket, key, expires=timedelta(seconds=5))
        assert read_status(old) == 200
        delivery.revoke(grant.snapshot)
        with pytest.raises(ContentHoldError):
            await storage.upload_build(entry, pid, grant=grant)
        for bucket in (storage.assets_bucket, storage.builds_bucket):
            with pytest.raises(ContentHoldError):
                await storage.get_presigned_url(key, bucket)
        assert not release_policy.approved(entry)
        assert read_status(old) == 200
        await asyncio.sleep(6)
        assert read_status(old) == 403
        assert storage.client.stat_object(storage.builds_bucket, key).size > 0
        print("MinIO anonymous 403, independent 5 s URL 200 after app withdrawal, 403 after expiry. Object retained.")
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
