import io
import json

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from impasto.bridge import Workspace
from impasto.cli import main
from impasto.trials import load_choices
from PIL import Image


@pytest.mark.parametrize("size", [110, 576])
def test_temporary_choices_match_single_previews_and_leave_no_files(tmp_path, size):
    c = Canvas(320, 180)
    mark = c.stroke("M20 30 L250 120", "red", 8, opacity=0.6)
    project = tmp_path / "bay.impasto"
    c.save(project)
    original = project.read_bytes()
    files = Workspace(tmp_path)
    edits = {name: [{"op": "update", "ids": [mark], "color": name}] for name in ("cyan", "gold")}
    box = (23, 17, 303, 150)

    def preview(actions):
        meta, png = files.preview_edit(project.name, c.version, actions, size=size, box=box)
        assert meta["revision"] == c.version and meta["preview_only"]
        return Image.open(io.BytesIO(png)).convert("RGBA")

    sheet = preview({"choices": edits})
    for i, steps in enumerate(edits.values(), 1):
        single = preview(steps)
        w, h = single.size
        x = i * (w + 6)
        assert sheet.crop((x, 23, x + w, 23 + h)).tobytes() == single.tobytes()
    assert project.read_bytes() == original and list(tmp_path.iterdir()) == [project]


def test_large_canvas_thumbnails_and_trial_panels_skip_full_rgba(monkeypatch):
    c = Canvas(8192, 4096)
    mark = c.stroke([(80, 70), (530, 180)], "red", 85)

    def no_full_read(*args, **kwargs):
        raise AssertionError("materialized the whole image to show a thumbnail")

    monkeypatch.setattr(type(c.snapshot()), "read", no_full_read)
    small = c.view(size=256).image()
    assert small.getbbox() and small.tobytes() == c.image(max_side=256).tobytes()
    trials = {
        name: (lambda d, color=name: d.update(mark, color=color)) for name in ("blue", "green")
    }
    sheet = c.try_edit(trials, size=256)
    assert sheet.crop((0, 23, 256, 23 + 128)).tobytes() == small.tobytes()


def test_reopen_trials_for_an_artist_without_the_original_script(tmp_path):
    c = Canvas(56, 44)
    c.fill("gray")
    c.save(tmp_path / "main.impasto")
    base = c.version
    file = tmp_path / "colors.impasto"
    c.try_edit(
        {"Z · warm": lambda d: d.fill("red"), "A": lambda d: d.fill("blue")},
        label="车灯与反光",
        keep=file,
    )
    candidate = Canvas.open(file)
    choices = candidate.summary()["choices"]
    assert list(choices) == ["Z · warm", "A"]
    candidate.deliver(tmp_path / "alternatives")
    copy = Canvas.open(tmp_path / "alternatives" / "alternatives.photomind")
    assert copy.summary()["choices"] == choices
    assert candidate.history()[-2]["label"] == "车灯与反光 · Z · warm"
    order = [base, *choices.values()]
    np.testing.assert_array_equal(candidate.review_versions(), candidate.review_versions(order))
    ws = Workspace(tmp_path)
    panels = ws.review("colors.impasto")[0]["panels"]
    assert [p["frame"]["revision"] for p in panels] == order
    with pytest.raises(ValueError, match="choice"):
        c.accept(file, choice="warm")
    c.accept(file, choice="Z · warm")
    assert c.history()[-1]["label"] == "车灯与反光 · Z · warm"
    assert c.sample(0, 0) == (255, 0, 0, 255)
    assert "choices" not in c.summary()
    assert c.undo() == base
    candidate.summary()["choices"].clear()
    assert candidate.summary()["choices"] == choices


def test_legacy_labels_and_corrupt_trial_index():
    c = Canvas(16, 16)
    d = c.draft()
    with d.edit("red"):
        d.fill("red")
    first = d.version
    d.undo()
    with d.edit("blue"):
        d.fill("blue")
    second = d.version
    assert c.accept(d, choice="red") and c.sample(1, 1)[0] == 255
    for bad in (
        None,
        [["one", first]],
        [["one", first], ["two", first]],
        [["one", first], ["one", second]],
        [["one", first], ["two", "missing"]],
        [["one", first], ["two", d.history()[0]["id"]]],
        [["one", first], [False, second]],
        [["one", first], ["broken"]],
    ):
        with pytest.raises(ValueError, match="trial"):
            load_choices(bad, d._history)


@pytest.mark.parametrize("n", [2, 3, 4])
def test_different_process_can_adopt_exact_candidate(tmp_path, n):
    main_path = tmp_path / "master.impasto"
    staged = tmp_path / "trial.impasto"
    c = Canvas(260, 110)
    c.fill("#ffdac9")
    base = c.version
    with c.edit("red"):
        c.fill("lime")
    c.undo()
    c.autosave(main_path)
    untouched = main_path.read_bytes()
    colors = ["red", "blue", "橙色", "gray"][:n]
    expected = {}

    def make(color):
        def paint(d):
            assert d.version == base and d.sample(0, 0) == (255, 218, 201, 255) and not d.tags()
            d.layer("Trial")
            key = d.stroke(
                [(50, 12), (50, 100)],
                "orange" if color == "橙色" else color,
                25,
                brush="oil",
                seed=42,
                wet=0.5,
            )
            d.tag("line", key)
            assert color not in expected
            expected[color] = (key, d.read(linear=True))

        return paint

    with c.selection((0, 0, 260, 65)):
        sheet = c.try_edit({k: make(k) for k in colors}, keep=staged, size=260)
    assert sheet.info["choices"] == colors
    assert main_path.read_bytes() == untouched
    assert n == len(expected) and len(c.history()) == 3 and not c.tags()
    assert c.redo() != base
    assert c.undo() == base
    assert c.sample(54, 30) == c.sample(54, 85)
    # The candidate labels are ordinary revision labels. An abandoned "red" child
    # from the source must not shadow this trial's "red" branch.
    d = Canvas.open(staged)
    assert [v["parent"] for v in d.history()[-n:]] == [base] * n
    assert len(d.history()) == 3 + n
    for name, (key, result) in expected.items():
        doc = Canvas.open(main_path)
        doc.accept(staged, choice=name)
        assert doc.tags() == {"line": (key,)} and doc.history()[-1]["label"] == name
        assert len(doc.history()) == 4 and doc.sample(54, 85) == c.sample(54, 85)
        np.testing.assert_array_equal(doc.read(linear=True), result)
        accepted = doc.version
        assert doc.undo() == base
        assert doc.redo() == accepted
        with pytest.raises(ConflictError):
            doc.accept(staged, choice=colors[-1])
    doc = Canvas.open(main_path)
    for name in (None, "unknown"):
        with pytest.raises(ValueError, match="choice"):
            doc.accept(staged, choice=name)
        assert doc.version == base
    doc.accept(staged, choice="red", label="Selected")
    doc.save(main_path)
    reopened = Canvas.open(main_path)
    assert reopened.history()[-1]["label"] == "Selected"
    np.testing.assert_array_equal(reopened.read(linear=True), expected["red"][1])
    assert reopened.undo() == base


def test_trial_failure_isolated_and_safe(tmp_path):
    c = Canvas(45, 45)
    base = c.version
    path = tmp_path / "failed.impasto"

    def ok(d):
        d.fill("cyan")

    def abort(d):
        d.fill("pink")
        raise LookupError("broken")

    with pytest.raises(LookupError):
        c.try_edit({"one": ok, "two": abort}, keep=path)
    assert not path.exists() and c.version == base and c.sample(2, 2)[3] == 0
    for choices in [
        {},
        {"one": ok},
        {"a": ok, "b": None},
        {" a": ok, "b": ok},
        {str(i): ok for i in range(5)},
    ]:
        with pytest.raises(ValueError):
            c.try_edit(choices, keep=path)
    c.save(path)
    with pytest.raises(ConflictError):
        c.try_edit({"one": ok, "two": ok}, keep=path)
    assert Canvas.open(path).version == base
    c.try_edit({"one": ok, "two": ok}, keep=tmp_path / "new.impasto")
    c.fill("red")
    with pytest.raises(ConflictError):
        c.accept(tmp_path / "new.impasto", choice="two")


def test_staged_action_lists(tmp_path, capsys):
    w = Workspace(tmp_path)
    master, alts = "base.impasto", "alternatives.impasto"
    c = Canvas(64, 64)
    c.save(tmp_path / master)
    recipes = {
        color: [
            {"op": "layer", "name": color, "as": "layer"},
            {"op": "fill", "color": color, "layer": "$layer"},
        ]
        for color in ("blue", "green")
    }
    args = [
        "stage-edit",
        str(tmp_path / master),
        str(tmp_path / alts),
        str(tmp_path / "pair.png"),
        "--base",
        c.version,
        "--json",
        json.dumps({"actions": recipes}),
    ]
    assert main(args) == 0
    assert json.loads(capsys.readouterr().out)["choices"] == ["blue", "green"]
    assert (
        main(
            [
                "accept",
                str(tmp_path / master),
                str(tmp_path / alts),
                "--base",
                c.version,
                "--choice",
                "blue",
            ]
        )
        == 0
    )
    d = w.open(master)
    assert d.sample(0, 0) == (0, 0, 255, 255) and d.undo() == c.version
    with pytest.raises(ConflictError):
        w.accept(master, alts, c.version, choice="green")
    recipes["blue"] = [{"op": "fill", "color": "red", "layer": "$layer"}]
    with pytest.raises(ValueError, match="reference"):
        w.stage_edit(master, "bad.impasto", w.open(master).version, recipes)
    assert not (tmp_path / "bad.impasto").exists()
