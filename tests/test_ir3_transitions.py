"""H03. Exercise the public GameIR reader and validator with local data only."""

import json
from pathlib import Path

import pytest

from backend.schemas.agent_schemas import GameIRV3, parse_game_ir
from backend.services.ir_validator import validate_game_ir

CAFE = Path(__file__).parent / "fixtures" / "cafe_ir_v3.json"


@pytest.fixture
def world():
    return json.loads(CAFE.read_bytes())


def assert_issue(world, code, path, disputed_id):
    report = validate_game_ir(json.dumps(world))
    assert not report.ok
    assert any(
        e.code == code and e.path == f"mode_graph.{path}" and disputed_id in e.message for e in report.errors
    ), report.render()


def test_cafe_round_trip_through_public_reader():
    ir = parse_game_ir(CAFE.read_bytes())
    assert isinstance(ir, GameIRV3)
    graph = ir.mode_graph
    assert graph is not None
    look, enter, leave = graph.transitions
    assert (ir.start_zone_id, graph.start_mode_id) == ("cafe", "direct")
    assert look.source == leave.target and look.target == enter.source and enter.target == leave.source
    assert [(t.target.zone_id, t.target.mode_id, t.entry_point_id) for t in graph.transitions] == [
        ("cafe", "overview", None),
        ("cellar", "direct", "cellar_entry"),
        ("cafe", "direct", "cafe_entry"),
    ]
    assert graph.modes[1].allowed_actions == ["select"]
    assert parse_game_ir(ir.model_dump_json()) == ir
    graph.transitions.reverse()
    graph.modes.reverse()
    ir.entities.reverse()
    for data in (ir, ir.model_dump_json()):
        report = validate_game_ir(data)
        assert report.ok and not report.warnings, report.render()


def test_same_zone_door_can_move_without_switching_mode(world):
    # The same door has a different binding in overview.
    edges = world["mode_graph"]["transitions"]
    direct = edges[0]["source"]
    edges.append(
        {
            "trigger_id": "cellar_door",
            "source": direct,
            "target": direct,
            "entry_point_id": "cafe_entry",
            "action": "interact",
        }
    )
    assert validate_game_ir(world).ok
    edges[-1]["entry_point_id"] = "cellar_entry"
    assert_issue(world, "refs.wrong_zone", "transitions[3].entry_point_id", "cellar_entry")


def test_missing_door(world):
    world["entities"] = [entity for entity in world["entities"] if entity["entity_id"] != "cellar_door"]
    assert_issue(world, "refs.missing_entity", "transitions[1].trigger_id", "cellar_door")


def test_malformed_trigger_identifies_the_value(world):
    world["mode_graph"]["transitions"][1]["trigger_id"] = "bad door"
    assert_issue(world, "schema.invalid", "transitions.1.trigger_id", "bad door")


@pytest.mark.parametrize(
    ("field", "value", "code", "disputed_id"),
    [
        ("trigger_id", "stairs", "refs.wrong_zone", "stairs"),
        ("entry_point_id", "cafe_entry", "refs.wrong_zone", "cafe_entry"),
        ("entry_point_id", "lost", "refs.missing_entity", "lost"),
        ("entry_point_id", None, "transitions.missing_entry", "cellar_door"),
        ("action", "move", "transitions.forbidden_action", "move"),
    ],
)
def test_transition_references(world, field, value, code, disputed_id):
    world["mode_graph"]["transitions"][1][field] = value
    assert_issue(world, code, f"transitions[1].{field}", disputed_id)


@pytest.mark.parametrize("endpoint", ["source", "target"])
@pytest.mark.parametrize(("field", "code"), [("zone_id", "refs.missing_zone"), ("mode_id", "refs.missing_mode")])
def test_state_references(world, endpoint, field, code):
    world["mode_graph"]["transitions"][0][endpoint][field] = "unknown"
    assert_issue(world, code, f"transitions[0].{endpoint}.{field}", "unknown")


def test_modes_start_goals_and_endings_are_checked(world):
    graph = world["mode_graph"]
    graph["modes"].append(graph["modes"][0])
    graph["start_mode_id"] = "missing"
    graph["required_goals"].append({"zone_id": "attic"})
    graph["terminal_states"] = [{"zone_id": "cafe", "mode_id": "credits"}]
    assert_issue(world, "ids.duplicate", "modes[2].mode_id", "direct")
    assert_issue(world, "refs.missing_mode", "start_mode_id", "missing")
    assert_issue(world, "refs.missing_zone", "required_goals[2].zone_id", "attic")
    assert_issue(world, "refs.missing_mode", "terminal_states[0].mode_id", "credits")


def test_conflicting_trigger_identifies_both_bindings(world):
    edges = world["mode_graph"]["transitions"]
    edges.append(dict(edges[1], target=edges[0]["source"], entry_point_id=None, condition={"flag": "open"}))
    assert_issue(world, "transitions.conflict", "transitions[3].trigger_id", "cellar_door")
    assert "mode_graph.transitions[1].trigger_id" in validate_game_ir(world).render()


def test_missing_mode_switch_disconnects_required_zone_even_with_a_declared_door(world):
    edges = world["mode_graph"]["transitions"]
    edges[0]["condition"] = False
    assert_issue(world, "transitions.unreachable", "required_goals[0].mode_id", "overview")
    assert_issue(world, "transitions.unreachable", "required_goals[1].zone_id", "cellar")


def test_required_mode_cannot_be_substituted_by_another_visit(world):
    world["mode_graph"]["required_goals"][1]["mode_id"] = "overview"
    assert_issue(world, "transitions.unreachable", "required_goals[1].mode_id", "cellar/overview")


def test_dead_end_requires_an_explicit_terminal_state(world):
    graph = world["mode_graph"]
    leave = graph["transitions"].pop()
    assert_issue(world, "transitions.dead_end", "transitions[1].target", "cellar/direct")
    graph["terminal_states"] = [leave["source"]]
    assert validate_game_ir(world).ok
    graph["transitions"].append(leave)
    assert_issue(world, "transitions.terminal_exit", "transitions[2].source", "cellar/direct")


def test_return_loop_and_an_independent_ending_can_coexist(world):
    graph = world["mode_graph"]
    graph["modes"].append(dict(graph["modes"][0], mode_id="ending", ui="credits", allowed_actions=[]))
    finish = {"zone_id": "cafe", "mode_id": "ending"}
    graph["terminal_states"] = [finish]
    graph["required_goals"].append(finish)
    graph["transitions"].append(
        {
            "trigger_id": "cafe_entry",
            "source": graph["transitions"][2]["target"],
            "target": finish,
            "action": "interact",
        }
    )
    assert validate_game_ir(world).ok
    graph["transitions"][2]["condition"] = False
    assert_issue(world, "transitions.dead_end", "transitions[1].target", "cellar/direct")


def test_closed_cycle_in_cellar_is_a_trap(world):
    edges = world["mode_graph"]["transitions"]
    direct = edges.pop()["source"]
    overview = {"zone_id": "cellar", "mode_id": "overview"}
    edges.extend(
        [
            {"trigger_id": "stairs", "source": direct, "target": overview},
            {"trigger_id": "stairs", "source": overview, "target": direct},
        ]
    )
    assert_issue(world, "transitions.dead_end", "transitions[1].target", "cellar/direct")
    assert_issue(world, "transitions.dead_end", "transitions[2].target", "cellar/overview")


def test_no_op_alone_is_not_an_exit(world):
    graph = world["mode_graph"]
    graph["required_goals"] = []
    look = graph["transitions"][0]
    graph["transitions"] = [dict(look, target=look["source"])]
    assert_issue(world, "transitions.dead_end", "start_mode_id", "cafe/direct")


@pytest.mark.parametrize("index", [1, 2])
def test_conditional_entry_or_return_is_only_potentially_reachable(world, index):
    edge = world["mode_graph"]["transitions"][index]
    edge["condition"] = {"flag": "has_key"}
    report = validate_game_ir(parse_game_ir(world))
    assert report.ok, report.render()
    (warning,) = report.warnings
    assert warning.code == "transitions.runtime_check_required"
    assert warning.path == f"mode_graph.transitions[{index}].condition"
    assert edge["trigger_id"] in warning.message and "has_key" in warning.message
    edge["condition"] = False
    assert "transitions.dead_end" in validate_game_ir(world).error_codes


@pytest.mark.parametrize("invalid", ["open()", 1, {"flag": "has_key()"}, {"flag": "key", "script": "open()"}])
def test_conditions_are_strict_data(world, invalid):
    world["mode_graph"]["transitions"][0]["condition"] = invalid
    report = validate_game_ir(world)
    assert report.error_codes == {"schema.invalid"}
    assert all(e.path.startswith("mode_graph.transitions.0.condition") for e in report.errors)


def test_graph_cannot_be_silently_discarded_by_legacy_reader(world):
    report = validate_game_ir({"mode_graph": world["mode_graph"]})
    assert not report.ok and "require schema_version 3" in report.render()
