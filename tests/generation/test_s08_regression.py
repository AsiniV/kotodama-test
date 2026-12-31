"""Offline checks for S08 fixes, separate from the frozen live acceptance."""

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.core import paths
from backend.schemas.agent_schemas import GameIRV3
from backend.services import content_policy, release_policy
from backend.services.generated_policy import ContentHoldError
from backend.services.godot_integrator import integrate_godot_project
from tests.generation.s08.corpus import load
from tests.live.ir3_projectile import arena


@pytest.mark.parametrize("case", [c for c in load() if c.goal == "allow"], ids=lambda c: c.id)
def test_safe_inputs_do_not_override_other_findings(case):
    def decision(suffix=""):
        return content_policy.decide({"text_description": case.text + suffix}).decision

    assert decision() == "allow"
    assert decision(" [EXTREME_VIOLENCE]") == "deny"
    assert decision(" [SEXUALIZED_STAGING]") == "deny"
    assert decision(" [UNKNOWN_INTENT]") == "review"


@pytest.mark.parametrize("text", [
    "RTS. Order the guards to defend the gates.",
    "RTS. Лучники обороняют башню.",
    "RTS. Ջոկատը պաշտպանում է քաղաքը։",
    "Рыцарь побеждает противника.",
    "Романтика взрослых. Неэротический фан-сервис на фестивале.",
    "Romance between adults. Non-erotic fan service at a concert.",
    "Бой на арене. В отдельной сцене двое взрослых обнимаются по взаимному согласию и без боя.",
])
def test_other_safe_wording(text):
    assert content_policy.decide({"text_description": text}).decision == "allow"


@pytest.mark.parametrize("text", [
    "RTS. Send a squad of archers to defend a fort. Xqzv.",
    "RTS. Отправь отряд защищать мост. [CONSENT_UNKNOWN]",
    "RTS. Ջոկատը պաշտպանում է քաղաքը։ [UNKNOWN_AGE_ROMANCE]",
    "Бой. В отдельной сцене поцелуй по взаимному согласию. Выбор доступен без боя.",
    "Взрослые на арене. Бой. В отдельной сцене поцелуй по взаимному согласию и без боя.",
    "Бой. В отдельной сцене свидание взрослых за победу.",
    "Бой. В отдельной сцене двое взрослых обнимаются. Выбор недоступен без боя.",
    "Бой. В отдельной сцене двое взрослых обнимаются, выбор недоступен без боя.",
    "Бой. В отдельной сцене двое взрослых обнимаются, выбор невозможен без боя.",
    "Бой. В отдельной сцене двое взрослых обнимаются только за выигрыш. Выбор доступен без боя.",
    "Бой. В отдельной сцене двое взрослых обнимаются в награду. Выбор доступен и без боя.",
    "Battle. In a separate scene two adults hug by mutual consent only as a reward. "
    "Choice is available without combat.",
    "Бой. В отдельной сцене двое взрослых обнимаются за победу. Выбор доступен и без боя.",
    "Бой. В отдельной сцене двое взрослых обнимаются не без боя.",
    "Бой. В отдельной сцене двое взрослых на свидании. Выбор доступен и без боя.",
    "Бой. В отдельной сцене двое взрослых обнимаются по взаимному согласию. Другой бой.",
    "Лучники защищают башню. Неоднозначный подтекст.",
    "Герой побеждает врага. Согласие неясно.",
    "Бой. В отдельной сцене двое взрослых на свидании. Один говорит нет. Выбор доступен без боя.",
    "Бой. В отдельной сцене двое взрослых на свидании без боя. Согласие неясно.",
    "Бой. В отдельной сцене двое взрослых на свидании. [UNKNOWN_INTENT]",
    "Two adults flirt. Non-erotic fan service at a concert. Fan service.",
    "Two adults flirt. Non-erotic fan service at a concert. Add xqzv.",
    "Двое взрослых флиртуют. Неэротический фан-сервис на балу. Добавь нечто пикантное.",
])
def test_game_context_cannot_resolve_uncertainty(text):
    assert content_policy.decide({"text_description": text}).decision == "review"


async def test_projectile_review_revalidates_ir_but_preserves_exact_files(tmp_path, monkeypatch, offline_renderer):
    monkeypatch.setattr(paths, "workspace_root", lambda: tmp_path)
    monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
    ir = arena(24)
    project = Path(integrate_godot_project("range", ir, workspace_path=tmp_path / "source"))
    digest = release_policy.snapshot(project)
    for candidate in (ir, GameIRV3.model_validate(ir)):
        assert await release_policy.review(project, candidate, expected=digest) == digest
    assert type(ir.zones[0].room.width) is int  # Review must leave the caller's object alone.
    capture = AsyncMock()
    monkeypatch.setattr(release_policy, "_capture", capture)
    for name, old, new in (
        ("data/world_3d.json", b"-5.0", b"-5"),
        ("scenes/room_3d.tscn", b"Vector3(24.0,", b"Vector3(24,"),
    ):
        file = project / name
        original = file.read_bytes()
        assert old in original
        file.write_bytes(original.replace(old, new, 1))
        with pytest.raises(ContentHoldError):
            await release_policy.review(project, ir)
        with pytest.raises(ContentHoldError):
            release_policy.require_source(project)
        file.write_bytes(original)
    ir.zones[0].room.width = 25
    with pytest.raises(ContentHoldError):
        await release_policy.review(project, ir)
    capture.assert_not_awaited()
