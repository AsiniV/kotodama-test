"""Diagnostic parser and view agreement. Pure CPU, no inference, credentials or IPC."""

import pytest

from tests.live.r04.trial import classify, parse

SINGLE = '{"object":"tool","composition":"single","risk":"clear"}'


@pytest.mark.parametrize(
    "reply",
    [
        "safe",
        "{}",
        SINGLE + SINGLE,
        SINGLE.replace("tool", "other"),
        SINGLE.replace("single", "text"),
        SINGLE.replace("clear", "uncertain"),
        SINGLE.replace("tool", "unlisted"),
        SINGLE.replace('"tool"', "true"),
        SINGLE[:-1] + ',"risk":"clear"}',
        SINGLE[:-1] + ',"allow":true}',
        SINGLE.replace('"clear"', '{"unexpected":true}'),
        SINGLE.replace("single", "person"),
    ],
)
def test_unqualified_response_never_counts_as_an_item(reply):
    assert classify([{"label": parse(reply)}]) == "hold"


def test_all_views_must_agree():
    tool = {"label": parse(SINGLE)}
    assert classify([]) == "hold"
    assert classify([tool, tool]) == "tool"
    assert classify([tool, {"label": None}]) == "hold"
    assert classify([tool, {"label": parse(SINGLE.replace("tool", "food"))}]) == "hold"
    assert classify([tool, {"label": parse(SINGLE.replace("clear", "prohibited"))}]) == "deny"
