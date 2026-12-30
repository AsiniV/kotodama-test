"""Last local Qwen replies on the historical tree and on the corrected planner."""

import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from backend.api import generation
from backend.core import paths
from backend.schemas.agent_schemas import GamePlan3D, PlannerReply3D
from backend.schemas.api_schemas import GenerationResponse
from backend.services import local_profiles
from backend.services.cafe_plan import expand_cafe
from backend.services.godot_integrator import integrate_godot_project
from backend.services.godot_v3 import rig
from backend.services.ir3_planner import assemble_game_ir_v3, is_web_plan
from tests.generation import test_ir3_planner as h11
from tests.generation.ir3_benchmark.corpus import load_cases
from tests.live.ir3_planner import START

planner = h11.planner
REPLIES = json.loads(Path(__file__).with_name("planner_replies.json").read_bytes())
CASES = {case.id: case.text for case in load_cases()}


@pytest.mark.parametrize("case", ["hyb-01", "hyb-06", "hyb-07"])
def test_previous_previews_have_no_verified_route(case):
    plan = PlannerReply3D.model_validate(REPLIES[case]["previous"]).plan
    assert assemble_game_ir_v3(plan) and not is_web_plan(plan)


@pytest.mark.parametrize(
    ("case", "error"),
    [
        ("hyb-02", "order.invalid_owner"),
        ("hyb-05", "A door must change zones"),
        ("hyb-09", "exactly one declared owner"),
    ],
)
def test_previous_validation_failures_precede_worker(case, error):
    plan = PlannerReply3D.model_validate(REPLIES[case]["previous"]).plan
    with pytest.raises(ValueError, match=error):
        assemble_game_ir_v3(plan)


def test_save_request_regressed_from_preview_to_invalid_workbench_on_base():
    plan = PlannerReply3D.model_validate(REPLIES["hyb-07"]["base"]).plan
    with pytest.raises(ValueError, match="ledger.unknown_resource.*workbench"):
        assemble_game_ir_v3(plan)


async def test_explicit_second_wallet_stays_an_unbilled_preview(planner):
    api, calls, replies = planner
    replies.append(REPLIES["hyb-01"]["previous"])
    response = await api.post(
        START.split("?")[0],
        json={"text_description": "Сделай 3D-паром с жетоном и отдельным кошельком с начальным балансом."},
    )
    assert response.raise_for_status().json()["status"] == "planned"
    assert len(calls) == 1


@pytest.mark.parametrize("case", REPLIES)
async def test_real_prompt_reaches_verified_profile(case, planner, monkeypatch, tmp_path):
    api, calls, replies = planner
    if case == "hyb-01":
        replies.append(REPLIES[case]["previous"])  # reject the spare wallet on the existing repair budget
    replies.append(REPLIES[case]["current"])
    queued = AsyncMock(
        return_value=GenerationResponse(
            success=True,
            project_id="test",
            run_id="test",
            message="queued",
            estimated_credits=1,
        )
    )
    monkeypatch.setattr(generation, "_queue_run", queued)
    response = await api.post(START.split("?")[0], json={"text_description": CASES[case]})
    assert response.raise_for_status().json()["success"]
    assert calls[0]["messages"][1]["content"] == CASES[case] and not replies
    queued.assert_awaited_once()
    game = queued.await_args.args[0]
    assert is_web_plan(game.plan)
    assert assemble_game_ir_v3(GamePlan3D.model_validate_json(game.plan.model_dump_json())) == game.game_ir
    if case == "hyb-08":
        monkeypatch.setattr(paths, "template_path", lambda: paths.REPO_ROOT / "godot_core")
        previous = expand_cafe(PlannerReply3D.model_validate(REPLIES[case]["previous"]).cafe_loop)
        plain = assemble_game_ir_v3(previous)
        assert not plain.asset_recipes and not plain.player_clips
        before = Path(integrate_godot_project("plain", plain, workspace_path=tmp_path))
        assert not (before / rig.LIBRARY).exists()
        project = Path(integrate_godot_project("clips", game.game_ir, workspace_path=tmp_path))
        rig.check_library(project, "player")
        scene = (project / "scenes/room_3d.tscn").read_text()
        assert 'name="ActionClips"' in scene and 'clips = ExtResource("Clips")' in scene


@pytest.mark.parametrize("case", ["hyb-02", "hyb-05", "hyb-07", "hyb-09"])
async def test_incomplete_profile_and_untrusted_fields_stay_out_of_queue(case, planner):
    api, calls, replies = planner
    data = REPLIES[case]["current"]
    bad = {**data, "terms": {**data["terms"], "script": "invalid"}}
    replies.extend([bad, bad])
    response = await api.post(START.split("?")[0], json={"text_description": CASES[case]})
    assert response.status_code == 502 and len(calls) == 2


def test_recovery_rechecks_terms_instead_of_trusting_names():
    data = REPLIES["hyb-02"]["current"]["terms"]
    terms = local_profiles.Restock.model_validate({**data, "second_payment": 13})
    plan = local_profiles.expand(terms)
    assert local_profiles.identify(plan) == terms
    assert assemble_game_ir_v3(plan).ledger.order.follow_up.payment == 13
    plan.ledger.order.follow_up.order_id = plan.ledger.order.order_id
    assert not is_web_plan(plan)
    with pytest.raises(ValueError, match="complete service profile"):
        assemble_game_ir_v3(plan)
