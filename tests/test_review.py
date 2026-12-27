"""Reviewed native files, across real save boundaries and the desktop loader."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from impasto import Canvas, ConflictError, review

from desktop.engine import Studio


def project(folder, *, compact=False):
    path = folder / "原稿.photomind"
    doc = Canvas(112, 80)
    with doc.edit("Poster"):
        doc.fill("#193652")
        title = doc.layer("title")
        doc.stroke([(15, 30)], "red", 5)
        doc.layer("cover")
        doc.polygon([(60, 0), (112, 0), (112, 80), (60, 80)], "white")
    if compact:
        doc.export(path, policy="compact")
    else:
        doc.save(path)
    return path, doc.version, title


def brief(title):
    return {
        "task": "Update 标题",
        "within": [0, 0, 90, 70],
        "protect": [[65, 20, 85, 40]],
        "layers": [title],
        "notes": [{"box": [12, 3, 36, 45], "text": "更醒目 <b>"}],
    }


@pytest.mark.parametrize("compact", [False, True])
def test_detached_roundtrip_undo_and_redo(tmp_path, compact):
    path, base, title = project(tmp_path, compact=compact)
    before = path.read_bytes()
    issue = review.issue(path, base, **brief(title))
    work = Path(issue["project"])
    assert work.name in issue["brief"] and path.name not in issue["brief"]
    assert not review.inspect(path, work)["changed"]
    first = Canvas.open(work)
    first.stroke([(23, 25)], "gold", 6, layer=title)
    first.save()
    other = Canvas.open(work)
    other.fill("lime")  # discarded branch must stay in the independent copy
    discarded = other.version
    other.undo()
    other.stroke([(40, 25)], "purple", 5, layer=title)
    other.save()
    preview = tmp_path / "comparison.png"
    report = review.inspect(path, work, preview=preview)
    assert preview.is_file() and report["steps"] == 2
    assert report["notes"] == [{"box": (12, 3, 36, 45), "text": "更醒目 <b>"}]
    assert not report["violations"] and report["pixels"]["outside"] == 0
    assert [row["id"] for row in report["layers"]] == [title]
    assert path.read_bytes() == before
    accepted = review.accept(path, work, report["ticket"])
    after = Canvas.open(path)
    assert accepted["revision"] == after.version and discarded not in after._history
    assert discarded in Canvas.open(work)._history
    np.testing.assert_array_equal(after.read(), other.read())
    assert after.undo() == base
    after.save()
    restored = Canvas.open(path)
    assert restored.redo() == accepted["revision"]
    np.testing.assert_array_equal(restored.read(), other.read())
    with pytest.raises(ConflictError):
        review.accept(path, work, report["ticket"])


@pytest.mark.parametrize(
    "case, violation",
    [
        ("wrong-layer", "layer"),
        ("hidden", "protected"),
        ("outside", "outside"),
        ("partial", "outside"),
        ("reorder", "structure"),
        ("mask", "masked"),
        ("ppi", "settings"),
        ("tags", "tags"),
    ],
)
def test_constraints_check_content_not_just_labels(tmp_path, case, violation):
    path, base, title = project(tmp_path)
    work = review.issue(path, base, **brief(title))["project"]
    agent = Canvas.open(work)
    if case == "wrong-layer":
        agent.fill("yellow")
    elif case == "reorder":
        agent.layer("title")
    elif case == "mask":
        agent.configure(title, opacity=0.5)
    elif case == "ppi":
        agent.resize(ppi=300)
    elif case == "tags":
        agent.tag("date", [agent.stroke([(12, 18)], "red", 3, layer=title)])
    else:
        point = {"hidden": (75, 30), "outside": (101, 30), "partial": (89, 16)}[case]
        agent.stroke([point], "blue", 10, layer=title)
    agent.save()
    report = review.inspect(path, work)
    assert violation in report["violations"] and report["ticket"] is None
    if case == "hidden":
        assert report["pixels"]["count"] == 0
    with pytest.raises(ConflictError):
        review.accept(path, work, None)
    assert Canvas.open(path).version == base


@pytest.mark.parametrize("target", ["work", "source", "brief", "foreign", "ticket"])
def test_changed_since_inspection(tmp_path, target):
    path, base, title = project(tmp_path)
    issued = review.issue(path, base, **brief(title))
    work = Path(issued["project"])
    doc = Canvas.open(work)
    doc.stroke([(15, 18)], "lime", 4, layer=title)
    doc.save()
    ticket = review.inspect(path, work)["ticket"]
    if target == "work":
        doc.save()  # same head, different save token
    elif target == "source":
        original = Canvas.open(path)
        original.fill("teal")
        original.undo()
        original.save()
    elif target == "brief":
        request = Path(issued["request"])
        record = json.loads(request.read_bytes())
        record["scope"]["layers"] = []
        request.write_text(json.dumps(record), encoding="utf8")
    elif target == "foreign":
        work.unlink()
        Canvas(112, 80).save(work)
    else:
        ticket = "wrong"
    unchanged = path.read_bytes()
    with pytest.raises(ConflictError):
        review.accept(path, work, ticket)
    assert path.read_bytes() == unchanged and work.exists()


def test_issue_validation_and_locked_layers(tmp_path):
    path, base, title = project(tmp_path)
    for args in [
        {"layers": ["title"]},
        {"within": [-1, 0, 1, 2]},
        {"within": [False, 1, 2, 3]},
        {"protect": [None]},
        {"notes": [{"box": [0, 0, 5, 6]}]},
        {"task": " "},
    ]:
        with pytest.raises(ValueError):
            review.issue(path, base, **(brief(title) | args))
    assert not list(tmp_path.glob("review-*"))
    doc = Canvas.open(path)
    doc.configure(title, locked=True)
    doc.save()
    with pytest.raises(PermissionError):
        review.issue(path, doc.version, **brief(title))
    work = review.issue(path, doc.version, task="paint")["project"]
    agent = Canvas.open(work)
    agent.configure(title, locked=False)
    agent.save()
    assert "locked" in review.inspect(path, work)["violations"]


@pytest.mark.parametrize("action", ["discard", "adopt", "blocked", "stale", "brief", "dirty"])
def test_background_review_is_bound_to_editor(tmp_path, action):
    path, base, title = project(tmp_path)
    app = Studio(tmp_path)
    try:
        app.request("open", 1, path=path)
        doc = app.sessions[1].doc
        request = dict(base=base, **brief(title))
        if action == "dirty":
            doc.name_version(base, "unsaved")
            with pytest.raises(ConflictError):
                app.request("reviewDraft", 1, request)
            assert not list(tmp_path.glob("review-*"))
            return
        issue = app.request("reviewDraft", 1, request)
        work = Path(issue["project"])
        writer = Canvas.open(work)
        writer.stroke([(20, 20)], "lime", 4, layer=title)
        writer.stroke([(76 if action == "blocked" else 35, 25)], "red", 5, layer=title)
        writer.save()
        app.request("receiveStart", 1, {"base": base, "review": True}, work)
        app.receiving.future.result(timeout=10)
        data = app.request("receivePoll", 1)
        assert data["report"]["steps"] == 2
        np.testing.assert_array_equal(np.asarray(data["image"]), writer.read())
        assert doc.version == base and work.exists()
        if action == "blocked":
            assert "ticket" not in data and app.sessions[1].trial is None
            with pytest.raises(ConflictError):
                app.request("adopt", 1, {"base": base, "ticket": writer.version})
            return
        body = {"base": base, "ticket": data["ticket"]}
        if action == "discard":
            app.request("discard", 1, body)
            assert app.sessions[1].trial is None
        elif action == "adopt":
            app.request("adopt", 1, body)
            np.testing.assert_array_equal(doc.read(), writer.read())
            assert doc.undo() == base
        else:
            if action == "stale":
                writer.fill("yellow")
                writer.save()
            else:
                Path(issue["request"]).write_bytes(b"{}")
            with pytest.raises(ConflictError):
                app.request("adopt", 1, body)
        assert Canvas.open(path).version == doc.version == base and work.exists()
    finally:
        app.loader.shutdown()


def test_cli_review_across_processes(tmp_path):
    path, base, title = project(tmp_path)
    request = tmp_path / "brief.json"
    request.write_text(json.dumps(brief(title)), encoding="utf8")

    def command(*args):
        return json.loads(
            subprocess.check_output([sys.executable, "-m", "impasto", "handoff", path, *args])
        )

    work = command("--issue", request, "--base", base)["project"]
    agent = Canvas.open(work)
    agent.stroke([(21, 21)], "red", 6, layer=title)
    agent.save()
    report = command("--inspect", work, "--preview", tmp_path / "review.png")
    result = command("--accept", work, "--ticket", report["ticket"])
    assert result["revision"] == Canvas.open(path).version != base
