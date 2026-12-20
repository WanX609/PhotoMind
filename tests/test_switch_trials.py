"""A selected look spans multiple layers. Keep later independent painting intact."""

import json
import shutil

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.cli import main


def stage(root):
    c = Canvas(90, 60)
    sky = c.layer("sky")
    line = c.stroke("M10 10 L20 30", "gray", 4)
    c.layer("ground")
    pool = c.ellipse(10, 40, 7, 4, "white")
    c.layer("post")
    post = c.stroke([(70, 10), (70, 50)], "black", 2)
    c.tag("post", post)
    c.save(root / "base.impasto")
    path = root / "trials.impasto"

    def paint(ink):
        def apply(d):
            d.update([pool, line], color=ink)
            d.layer("glow")
            dot = d.stroke([(19, 20)], ink, 22, brush="soft")
            d.tag("light", dot)

        return apply

    c.try_edit({"cool": paint("cyan"), "warm": paint("orange")}, keep=path)
    c.accept(path, choice="cool")
    return c, path, sky, line, pool, post


@pytest.mark.parametrize("reopen", (False, True))
def test_switch_after_independent_edits_then_switch_back(tmp_path, reopen):
    c, path, _, line, pool, post = stage(tmp_path)
    c.update(post, size=8)
    with c.edit("Luggage"):
        group = c.group("details")
        active = c.layer("case", parent=group)
        bag = c.stroke([(52, 42), (65, 42)], "red", 17)
        c.tag("bag", [bag, post])
    p = tmp_path / "work.impasto"
    if reopen:
        c.save(p)
        c = Canvas.open(p)
    cold = c.read(linear=True)
    v = c.version
    old_tag = c.tags()["light"]
    with pytest.raises(ConflictError):
        c.accept(path, choice="warm")
    c.accept(path, choice="warm", replace="cool")
    assert np.any(c.read(linear=True) != cold)
    assert c.tags()["light"] != old_tag
    assert c.active == active and c.tags()["bag"] == (bag, post)
    assert c.inspect(line)["color"][:3] == (255, 165, 0)
    assert c.inspect(pool)["args"][1][:3] == (255, 165, 0)
    assert c.inspect(post)["size"] == 8
    assert c.inspect(bag)["layer"] == active
    warm = c.read(linear=True)
    w = c.version
    c.save(p)
    d = Canvas.open(p)
    np.testing.assert_array_equal(d.read(linear=True), warm)
    assert d.undo() == v
    np.testing.assert_array_equal(d.read(linear=True), cold)
    assert d.redo() == w
    d.accept(path, replace="warm", choice="cool")
    np.testing.assert_array_equal(d.read(linear=True), cold)
    assert d.tags()["light"] == old_tag


@pytest.mark.parametrize(
    "case",
    ("repaint", "delete", "clip", "reorder", "lock", "tag", "ref", "same", "bad", "other", "base"),
)
def test_conflict_leaves_all_saved_edits_intact(tmp_path, case):
    c, path, sky, _, pool, post = stage(tmp_path)
    before, after = "cool", "warm"
    if case == "repaint":
        # Same mark IDs and operation count, different source values.
        c.update(pool, color="purple")
    if case == "delete":
        c.remove_layer(sky)
    if case == "clip":
        c.layer("Later", clip=True)
    if case == "reorder":
        c.move_layer("post", index=0)
    if case == "lock":
        c.configure(sky, locked=True)
    if case == "tag":
        c.tag("light", post)
    if case == "ref":
        c.tag("later", c.tags()["light"])
    if case == "same":
        after = before
    if case == "bad":
        before = "typo"
    if case == "other":
        c = Canvas(90, 60)
        c.fill("red")
    if case == "base":
        c.undo()
    p = tmp_path / "work.impasto"
    c.autosave(p)
    original = p.read_bytes()
    head = c.version
    state = c.read()
    with pytest.raises((ConflictError, PermissionError, ValueError)):
        c.accept(path, replace=before, choice=after)
    assert p.read_bytes() == original and c.version == head
    np.testing.assert_array_equal(c.read(), state)


def test_cli_switch_preserves_current_base_guard_and_is_replayable(tmp_path, capsys):
    c, trial, _, _, _, _ = stage(tmp_path)
    c.layer("later")
    c.stroke([(3, 3)], "pink", 2)
    src = tmp_path / "before.impasto"
    p = tmp_path / "after.impasto"
    c.save(src)
    shutil.copyfile(src, p)
    args = [
        "accept",
        str(p),
        str(trial),
        "--choice",
        "warm",
        "--replace",
        "cool",
        "--base",
        c.version,
    ]
    assert main(args) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["revision"] != c.version
    d = Canvas.open(p)
    assert d.undo() == c.version
    np.testing.assert_array_equal(c.read(), d.read())
    assert main(args) != 0
    assert Canvas.open(p).version == result["revision"]


def test_compare_two_open_projects_ignores_file_identity_but_sees_older_layer_edits(tmp_path):
    c, trial, _, line, _, _ = stage(tmp_path)
    old = Canvas.open(tmp_path / "base.impasto")
    assert {n["name"] for n in c.edit_report(old)["layers"]} == {"sky", "ground", "glow"}
    c.save(tmp_path / "work.impasto")
    other = Canvas.open(tmp_path / "work.impasto")
    assert c.edit_report(other)["layers"] == []
    assert c.find(since=other).ids == ()
    assert c.look(since=other).info["impasto"]["changes"]["count"] == 0
    v = c.version
    c.update(line, color="cyan")
    assert c.edit_report(v)["layers"] == []
    assert c.recent_versions(2) == [old.version, c.version]
    c.layer("suitcase")
    case = c.stroke("M61 40 L78 45", "red", 4)
    zone = (50, 30, 90, 60)
    assert c.find(since=other).ids == (case,)
    assert c.edit_report(other, within=zone)["pixels"]["outside"] == 0
    other.accept(trial, replace="cool", choice="warm")
    expected = c.edit_report(other, within=zone)
    assert expected["pixels"]["outside"] > 0
    img = c.look(since=other)
    assert img.info["impasto"]["since"] == other.version
    assert img.info["impasto"]["changes"]["count"] == expected["pixels"]["count"]
    c.accept(trial, replace="cool", choice="warm")
    assert c.edit_report(other, within=zone)["pixels"]["outside"] == 0
    assert [n["name"] for n in c.edit_report(other)["layers"]] == ["suitcase"]
    with pytest.raises(ValueError, match="sizes differ"):
        c.look(since=Canvas(6, 7))
    with pytest.raises(RuntimeError), other.edit("pending"):
        c.edit_report(other)


def test_adopted_noop_and_reordering_on_reopen(tmp_path):
    c = Canvas(64, 64)
    c.fill("olive")
    c.layer("another")
    c.stroke([(43, 40)], "white")
    v = c.version
    c.save(tmp_path / "original.impasto")
    choices = tmp_path / "choices.impasto"
    c.try_edit({"same": lambda d: None, "new": lambda d: d.fill("blue")}, keep=choices)
    c.accept(choices, choice="same")
    assert c.edit_report(v)["layers"] == []
    c.move_layer("another", index=0)
    changed = c.edit_report(v)
    assert changed["root_order_changed"] and changed["pixels"]["count"]
    assert c.edit_report(Canvas.open(tmp_path / "original.impasto")) == changed
