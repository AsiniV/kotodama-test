"""Validate translation destinations before publishing any JSON in a batch."""

import json
import os
import re
import stat
from collections.abc import Iterable
from contextlib import ExitStack, suppress
from pathlib import Path
from uuid import uuid4

from backend.schemas.agent_schemas import LocalizationFile, LocalizationTable

_LOCALE = re.compile(r"[a-z]{2}(?:[-_][A-Z]{2})?")


def _check_locale(locale: str) -> None:
    if not _LOCALE.fullmatch(locale):
        raise ValueError(f"Invalid locale {locale!r}. Expected a code like en, pt_BR or ru-RU.")


def validate_locale_table(table: LocalizationTable) -> None:
    for locale in (table.default_locale, *table.entries):
        _check_locale(locale)


def _check_paths(directories: list[Path], names: Iterable[str]) -> None:
    # Walk from the workspace down. Never trust a resolved project as the root
    # until we have ruled out links, including dangling links, in the path.
    for directory in directories:
        try:
            mode = directory.lstat().st_mode
        except FileNotFoundError:
            return  # No remaining component or target can exist.
        if not stat.S_ISDIR(mode) or directory.is_junction():
            raise ValueError(f"Unsafe localization path through {directory.name!r}. Expected a directory.")
    for name in names:
        try:
            mode = (directories[-1] / name).lstat().st_mode
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(mode):
            raise ValueError(f"Unsafe localization path for {name!r}. Expected a regular file.")


def _open_directory(directories: list[Path], stack: ExitStack) -> tuple[Path, int | None]:
    # Pin each component on POSIX so a concurrent symlink swap cannot redirect
    # creation, replacement or cleanup. Windows uses the checked absolute path.
    if os.open not in os.supports_dir_fd:
        directories[-1].mkdir(parents=True, exist_ok=True)
        return directories[-1], None

    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(directories[0], flags)
    stack.callback(os.close, fd)
    for directory in directories[1:]:
        with suppress(FileExistsError):
            os.mkdir(directory.name, dir_fd=fd)
        fd = os.open(directory.name, flags, dir_fd=fd)
        stack.callback(os.close, fd)
    return Path("."), fd


def _publish(directories: list[Path], files: dict[str, dict]) -> None:
    _check_paths(directories, files)
    with ExitStack() as stack:
        base, fd = _open_directory(directories, stack)
        # Finish staging the whole batch before replacing even the first file.
        # Replacement also protects any hard-linked copies.
        pending = {}
        try:
            for name, payload in files.items():
                tmp = base / f".{uuid4().hex}.tmp"
                handle = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o666, dir_fd=fd)
                pending[name] = tmp
                with os.fdopen(handle, "w", encoding="utf-8") as stream:
                    json.dump(payload, stream, indent=2, ensure_ascii=False)
            for name in files:
                os.replace(pending[name], base / name, src_dir_fd=fd, dst_dir_fd=fd)
                del pending[name]
        finally:
            for tmp in pending.values():
                os.unlink(tmp, dir_fd=fd)


def write_sidecars(project: Path, files: list[LocalizationFile]) -> None:
    batch = {}
    for file in files:
        _check_locale(file.locale)
        batch[f"{file.locale}.json"] = file.model_dump()
    assets = project / "assets"
    _publish([project.parent, project, assets, assets / "localization"], batch)


def discard_sidecars(project: Path, files: list[LocalizationFile]) -> None:
    """Retire only the previous attempt's sidecars, with the same checks as publication."""
    names = []
    for file in files:
        _check_locale(file.locale)
        names.append(f"{file.locale}.json")
    assets = project / "assets"
    directories = [project.parent, project, assets, assets / "localization"]
    _check_paths(directories, names)
    with ExitStack() as stack:
        base, fd = _open_directory(directories, stack)
        for name in names:
            with suppress(FileNotFoundError):
                os.unlink(base / name, dir_fd=fd)


def check_runtime_table(project: Path, table: LocalizationTable) -> None:
    """Run before the integrator creates directories or copies the template."""
    validate_locale_table(table)
    _check_paths([project.parent, project, project / "data"], ["localization.json"])


def write_runtime_table(project: Path, table: LocalizationTable) -> None:
    _publish([project.parent, project, project / "data"], {"localization.json": table.model_dump()})
