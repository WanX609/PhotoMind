"""Desktop publication validates exactly what the independent SDK consumes."""

import json

import pytest
from impasto.tool_packs import decode

from desktop.engine import Studio


def snapshot():
    return {
        "package": {
            "manifest": {
                "api": 2,
                "id": "shared.p123",
                "name": "Ink",
                "version": "1.0.0",
                "description": "sample.ink",
                "swatches": ["#224466"],
                "canvases": [{"name": "Paper", "width": 240, "height": 300}],
            },
            "techniques": {
                "ink": {
                    "format": "impasto.technique.1",
                    "description": "Ink",
                    "actions": [{"op": "fill", "color": "#224466"}],
                    "defaults": {},
                }
            },
        }
    }


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["techniques"]["ink"]["actions"][0].update(op="typo_fill"),
        lambda p: p["techniques"]["ink"]["actions"][0].update(unknown_option=1),
        lambda p: p.update(worker="function render(){}"),
        lambda p: p["manifest"].update(swatches=["invalid"]),
        lambda p: p["manifest"].update(canvases=[{"name": "Test", "width": 0, "height": 1}]),
    ],
)
def test_failed_publication_uses_sdk_validation_without_touching_workspace(tmp_path, change):
    app = Studio(tmp_path)
    payload = snapshot()
    change(payload["package"])
    data = json.dumps(payload)
    with pytest.raises((ValueError, TypeError)) as expected:
        decode(data.encode())
    with pytest.raises(type(expected.value)) as actual:
        app.request("validateAgentData", 0, {"data": data})
    assert str(expected.value) == str(actual.value)
    assert not app.sessions and not list(tmp_path.iterdir())


@pytest.mark.parametrize("tools", [True, False])
def test_publication_does_not_create_a_document_or_invoke_a_recipe(tmp_path, tools):
    app = Studio(tmp_path)
    payload = snapshot()
    if not tools:
        del payload["package"]["techniques"]
    data = json.dumps(payload)
    assert app.request("validateAgentData", 0, {"data": data}) == {}
    assert decode(data.encode()) == payload["package"]
    assert not app.sessions and not list(tmp_path.iterdir())
