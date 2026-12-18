"""Opt-in, single-use MCP proposals. No candidate files or stale overwrites."""

import json

import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace


@pytest.fixture
def work(tmp_path):
    workspace = Workspace(tmp_path)
    path = "sea.impasto"
    receipt = workspace.create(path, 162, 125, [{"op": "fill", "color": "gold"}])
    return workspace, path, receipt["revision"]


def brush(color="blue"):
    return [
        {"op": "stroke", "path": [[45, 56], [98, 64]], "color": color, "size": 10, "as": "wave"}
    ]


def test_reuse_keeps_preview_pixels_and_mark_ids_even_if_recipe_changes(work, tmp_path):
    ws, name, base = work
    tech = ws.techniques
    tech.save("glow", brush())
    source = tmp_path / name
    original = source.read_bytes()
    box = [25, 30, 120, 105]
    meta, png = ws.preview_edit(
        name, base, {"try": [{"op": "use", "name": "glow", "as": "ink"}]}, box=box
    )
    assert original == source.read_bytes()
    assert not any(p.name not in {"techniques", name} for p in tmp_path.iterdir())
    assert ws._proposal.doc.render_stats()["cached_bytes"] == 0
    marks = ws._proposal.receipt["refs"]["ink"]
    tech.save("glow", brush("pink"), overwrite=True)
    ticket = {"accept": meta["trial"]}
    # Ordinary inspection cannot clear an explicitly kept proposal.
    ws.preview(name)
    ws.preview_edit(name, base, brush("white"))
    with pytest.raises(ConflictError, match="outside"):
        ws.apply(name, base, ticket, within=[1, 1, 4, 4])
    with pytest.raises(ValueError):
        ws.apply(name, base, ticket, box=[10, 10, 0, 0])
    assert original == source.read_bytes()
    result = ws.apply(name, base, ticket, within=box, box=box, label="Adopt ocean")
    assert result["png"] == png
    assert result["refs"]["ink"] == marks
    assert result["changes"]["outside"] == 0
    doc = Canvas.open(source)
    assert doc.version == result["revision"] and doc.history()[-1]["label"] == "Adopt ocean"
    doc.undo()
    assert doc.version == base
    assert ws._proposal is None
    with pytest.raises(ConflictError, match="unknown trial"):
        ws.apply(name, base, ticket)


def test_replacement_is_scoped_to_server_project_and_version(work, tmp_path):
    ws, name, base = work
    old = ws.preview_edit(name, base, {"try": brush()})[0]["trial"]
    token = ws.preview_edit(name, base, {"try": brush("salmon")})[0]["trial"]
    assert token != old
    for server, project, revision, key in [
        (ws, name, base, old),
        (Workspace(tmp_path), name, base, token),
        (ws, "other.impasto", base, token),
        (ws, name, "wrong", token),
    ]:
        with pytest.raises(ConflictError):
            server.apply(project, revision, {"accept": key})
    assert ws.open(name).version == base
    with pytest.raises(ValueError):
        ws.apply(name, base, {"accept": token}, batch={})
    result = ws.apply(name, base, {"accept": token}, feedback="look")
    assert result["changes"]["count"] > 0 and result["image"]


@pytest.mark.parametrize("move", ["edit", "undo", "rename"])
def test_no_resurrection_or_overwrite_of_concurrent_edit(work, tmp_path, move):
    ws, name, base = work
    ticket = {"accept": ws.preview_edit(name, base, {"try": brush()})[0]["trial"]}
    dest = tmp_path / name
    other = ws.open(name)
    other.fill("red")
    if move == "undo":
        other.undo()
    other.save(dest)
    actual = dest.read_bytes()
    if move == "rename":
        dest = dest.rename(tmp_path / "renamed.impasto")
    with pytest.raises(ConflictError):
        ws.apply(name, base, ticket)
    assert dest.read_bytes() == actual
    if move == "rename":
        assert not (tmp_path / name).exists()


def test_rejects_invalid_try_without_invalidating_a_good_one(work):
    ws, name, base = work
    token = ws.preview_edit(name, base, {"try": brush()})[0]["trial"]
    for invalid in [[], {}, None, [{"op": "unknown"}]]:
        with pytest.raises(ValueError):
            ws.preview_edit(name, base, {"try": invalid})
    assert ws.apply(name, base, {"accept": token})["revision"] != base


def test_technique_search_returns_no_unrelated_example(work):
    from impasto.bridge import reference

    ws, _, _ = work
    ws.techniques.save("my_brush", brush())
    data = reference("techniques:my", root=ws.root)["techniques:my"]
    assert data.keys() == {"found"} and data["found"][0]["name"] == "my_brush"
    assert "mist" not in json.dumps(data)


@pytest.mark.parametrize(
    "options",
    [
        {"within": [0, 0, 200, 40]},
        {"box": [32, 7, 16, 30]},
        {"box": [0, 0, 64, 64], "feedback": "look"},
    ],
)
def test_bad_region_is_rejected_before_painting(work, monkeypatch, options):
    ws, name, base = work
    monkeypatch.setattr(ws, "_apply", lambda *args: pytest.fail("painting already started"))
    with pytest.raises(ValueError, match="box"):
        ws.apply(name, base, brush(), **options)
    assert ws.open(name).version == base
