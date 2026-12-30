"""Owner/run bindings live independently of restorable game files and S05 evidence."""

import contextlib
import os
import re
import secrets
from dataclasses import dataclass
from pathlib import Path

from backend.services import release_policy as policy
from backend.services.generated_policy import ContentHoldError


def _key(project: str, run: str | None) -> str:
    return "grant-" + policy.sha(policy._encode([project, run]))


def revoke(snapshot: str) -> None:
    """Permanent content withdrawal across copies, projects, jobs and policy revisions."""
    root = policy.delivery_root()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not re.fullmatch("[0-9a-f]{64}", snapshot):
        raise ValueError("Invalid snapshot")
    # Existence alone denies. Even interruption before writing any data is safe.
    with contextlib.suppress(FileExistsError):
        (root / ("revoked-" + snapshot)).touch(mode=0o600, exist_ok=False)
    fd = os.open(root, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def quarantine(project: str, run: str | None) -> None:
    """A local recheck must finish successfully before this version may be read again."""
    policy._write(_key(project, run), {"policy": policy.version(), "decision": "review"},
                  root=policy.delivery_root())


def admit(project: str, owner: int, run: str | None, source: Path, expected: str | None = None) -> None:
    """Only under the generation lease or in the closed recheck tool. No HTTP grant route."""
    report = policy.require_source(source, expected)
    policy._write(_key(project, run), {
        "policy": report["policy"], "decision": "allow", "project": project, "owner": owner, "run": run,
        "snapshot": report["snapshot"], "thumbnail": report.get("thumbnail"), "revision": secrets.token_hex(16),
    }, root=policy.delivery_root())


@dataclass(frozen=True)
class Grant:
    project: str
    owner: int
    run: str | None
    snapshot: str
    thumbnail: str | None
    revision: str

    def check(self) -> None:
        if self != require(self.project, self.owner, self.run):
            raise ContentHoldError()

    def source(self, path: Path) -> None:
        self.check()
        policy.require_source(path, self.snapshot)

    def artifact(self, entry: Path, platform: str) -> str:
        """Authenticate the target and snapshot before reading any output, including magic bytes."""
        self.check()
        try:
            key = policy._artifact_key(entry)
            proof = policy._read(key)
            if (proof["target"] != key or proof["snapshot"] != self.snapshot
                    or proof["platform"] != platform or entry.name not in proof["files"]):
                raise ContentHoldError()
            return self.revision + "." + policy.sha(policy._encode(proof))
        except Exception:
            raise ContentHoldError() from None

    def files(self, entry: Path, platform: str, *, take: str | None = None, everything: bool = False,
              ticket: str | None = None) -> dict[str, bytes]:
        version = self.artifact(entry, platform)
        if ticket is not None and version != ticket:
            raise ContentHoldError()
        result = policy.verified_files(entry, take=take, everything=everything, expected=self.snapshot,
                                       proof_sha=version.split(".")[1])
        if version != self.artifact(entry, platform):
            raise ContentHoldError()
        return result


def require(project: str, owner: int | None, run: str | None) -> Grant:
    try:
        row = policy._read(_key(project, run), root=policy.delivery_root())
        if (owner is None or row["decision"] != "allow" or row["project"] != project
                or row["owner"] != owner or row["run"] != run):
            raise ContentHoldError()
        policy.require_report(row["snapshot"])
        return Grant(project, owner, run, row["snapshot"], row["thumbnail"], row["revision"])
    except Exception:
        raise ContentHoldError() from None
