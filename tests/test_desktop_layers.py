"""Exercise the desktop import and hand-back protocol without a window."""

import json
from concurrent.futures import wait
from hashlib import sha256
from threading import Event

import numpy as np
import pytest
from impasto import Canvas, ConflictError
from PIL import Image

from desktop.engine import Session, Studio
from desktop.recovery import Recovery


def painting():
    c = Canvas(191, 133, ppi=193)
    with c.edit("Morning"):
        c.configure(name="Hill")
        c.fill("#314053")
        c.layer("Foliage", mode="screen", opacity=0.85)
        mark = c.stroke([(8, 16), (146, 103)], "#b3b858", 17)
    return c, mark


def test_source_tags_follow_bindings_across_paint_rename_save_and_undo(tmp_path):
    doc, _ = painting()
    session = Session(doc)
    layer = doc.active
    slot = "example.svg.source-" + sha256(b"logo").hexdigest()
    data = json.dumps({"schema": 1, "records": {"logo": {"layer": layer}}}).encode()

    def tags():
        return {
            row["id"]: row["sourceTag"]
            for row in session.metadata()["layers"]
            if "sourceTag" in row
        }

    assert tags() == {}
    with doc.edit("Bind"):
        doc.set_attachment("example.svg", data)
        doc.set_attachment(slot, b"opaque bytes")
    assert tags() == {layer: "SVG"}
    cached = session._tags
    with doc.edit("Retouch"):
        doc.stroke([(5, 5), (8, 8)], "#000000", 1)
        doc.configure(name="Changed")
        doc.layer("Foliage")
    assert tags() == {layer: "SVG"} and session._tags is cached
    path = tmp_path / "bound.photomind"
    doc.save(path)
    doc = Canvas.open(path)
    session = Session(doc)
    assert tags() == {layer: "SVG"}
    assert all("sourceTag" not in row for row in doc.layers())
    doc.set_attachment(slot, None)
    assert tags() == {}
    doc.undo()
    assert tags() == {layer: "SVG"}
    doc.redo()
    assert tags() == {}


@pytest.mark.parametrize(
    "bad",
    [b"\xff", b"[" * 2000, b"[]", b'{"schema":1,"records":[]}', b" " * ((2 << 20) + 1)],
)
def test_unrecognized_source_indexes_do_not_interrupt_display(bad):
    doc, _ = painting()
    doc.set_attachment("example.svg", bad)
    doc.set_attachment("example.svg.source-" + sha256(b"logo").hexdigest(), b"x")
    assert all("sourceTag" not in row for row in Session(doc).display()["layers"])


@pytest.mark.parametrize("schema", [True, 1.0, 2])
def test_other_source_schemas_stay_opaque(schema):
    doc, _ = painting()
    index = {"schema": schema, "records": {"logo": {"layer": doc.active}}}
    doc.set_attachment("example.svg", json.dumps(index).encode())
    doc.set_attachment("example.svg.source-" + sha256(b"logo").hexdigest(), b"x")
    assert all("sourceTag" not in row for row in Session(doc).metadata()["layers"])


def imported(studio, source, background=True):
    if not background:
        return studio.request("open", 1, path=source)
    start = studio.request("openStart", 1, {"intent": "import"}, source)
    assert start["path"] is None
    studio.opening[1].future.result(timeout=8)
    return studio.request("openPoll", 1)


@pytest.mark.parametrize(
    ("suffix", "depth", "space"),
    [("psd", 8, "srgb"), ("PSD", 16, "linear"), ("ORA", None, "linear")],
)
@pytest.mark.parametrize("background", [True, False])
def test_imported_layers_are_unsaved_and_recoverable(tmp_path, suffix, depth, space, background):
    source = tmp_path / ("林间." + suffix)
    doc, _ = painting()
    doc.export(source, psd_depth=depth)
    original = source.read_bytes()
    backup = Recovery(tmp_path / "copies", delay=0)
    app = Studio(tmp_path, recovery=backup)
    try:
        result = imported(app, source, background)
        assert result["path"] is result["fileStamp"] is result["saved"] is None
        assert result["name"] == "林间"
        assert result["interchange"]["format"] == suffix.upper()
        assert result["blendSpace"] == space and result["depth"] == (depth or 16)
        assert app.sessions[1].awaiting_recovery is None
        assert [layer["name"] for layer in result["layers"]] == ["Hill", "Foliage"]
        assert app.sessions[1].doc.version == result["revision"]
        assert app.request("status", 1) == {"changed": False}
    finally:
        app.loader.shutdown()
        backup.flush()
    [recovered] = (tmp_path / "copies").glob("*.photomind")
    reopened = Canvas.open(recovered)
    assert reopened.composite_space == space
    np.testing.assert_array_equal(reopened.read(), np.asarray(result["image"]))
    assert source.read_bytes() == original


def setup(tmp_path):
    native, mark = painting()
    path = tmp_path / "master.photomind"
    native.save(path)
    with native.edit("Retouch"):
        native.stroke([(183, 128), (187, 126)], "#d37aa4", 4)
        native.configure(name="Spring")
        native.layer("Sun")
        native.stroke([(66, 41), (68, 39)], "#ffffaa", 23)
    external = tmp_path / "artist.psd"
    native.export(external)
    app = Studio(tmp_path)
    base = app.request("open", 1, path=path)["revision"]
    return app, base, external, path, mark


def review(app, base, source, **options):
    assert app.request("receiveStart", 1, {"base": base, **options}, source)["working"]
    assert not wait([app.receiving.future], timeout=8).not_done
    return app.request("receivePoll", 1, {"base": base})


def test_reference_review_protects_original_marks_and_rechecks_file(tmp_path):
    app, base, _, path, mark = setup(tmp_path)
    ref = tmp_path / "ref.png"
    doc = app.sessions[1].doc
    original = doc.read()
    before = path.read_bytes()
    try:
        Image.new("RGB", doc.size, "#444863").save(ref)
        result = review(app, base, ref, reference=True)
        assert "ticket" in result and doc.version == base
        assert result["report"]["marks"] == 2
        Image.new("RGB", doc.size, "#414f5f").save(ref, compress_level=0)
        with pytest.raises(ConflictError):
            app.request("adopt", 1, {"ticket": result["ticket"], "base": base})
        assert doc.version == base
        trial = review(app, base, ref, reference=True)
        report = trial["report"]
        assert report["candidate"]["mean_de76"] < report["before"]["mean_de76"]
        app.request("adopt", 1, {"ticket": trial["ticket"], "base": base})
        assert doc.version != base and doc.inspect(mark)
        assert path.read_bytes() == before
        np.testing.assert_array_equal(doc.read(), np.asarray(trial["image"]))
        doc.undo()
        np.testing.assert_array_equal(doc.read(), original)
        doc.export(ref, overwrite=True)
        assert "ticket" not in review(app, base, ref, reference=True)
        assert app.sessions[1].trial is None
    finally:
        app.loader.shutdown()


def test_external_trial_once_then_native_undo_redo_and_resave(tmp_path, monkeypatch):
    app, base, source, path, mark = setup(tmp_path)
    original = path.read_bytes()
    proof = source.read_bytes()
    doc = app.sessions[1].doc
    trial = review(app, base, source)
    assert trial["report"]["counts"]["patched"] == 1
    assert doc.version == base and doc.inspect(mark)
    app.request("discard", 1, {"ticket": trial["ticket"]})
    assert app.sessions[1].trial is app.sessions[1].receipt is None
    trial = review(app, base, source)
    with monkeypatch.context() as limited:

        def unexpected(*args, **kwargs):
            pytest.fail("No second render or import when accepting reviewed pixels")

        limited.setattr("impasto.layered.read", unexpected)
        limited.setattr("desktop.engine._thumbnail", unexpected)
        limited.setattr(Canvas, "image", unexpected)
        adopted = app.request("adopt", 1, {"base": base, "ticket": trial["ticket"]})
    assert doc.version == adopted["revision"] != base and doc.inspect(mark)
    assert path.read_bytes() == original and app.sessions[1].saved == base
    assert next(x for x in adopted["layers"] if x["name"] == "Sun")["thumb"]
    np.testing.assert_array_equal(doc.read(), np.asarray(trial["image"]))
    app.request("navigate", 1, {"base": doc.version, "revision": base})
    assert doc.version == base and len(doc.layers()) == 2
    app.request("navigate", 1, {"base": base, "revision": adopted["revision"]})
    assert len(doc.layers()) == 3 and doc.inspect(mark)
    assert not review(app, doc.version, source)["report"]["changed"]
    app.request("save", 1, {"base": doc.version})
    new = Canvas.open(path)
    assert new.inspect(mark)
    np.testing.assert_array_equal(new.read(), np.asarray(trial["image"]))
    assert source.read_bytes() == proof


@pytest.mark.parametrize("conflict", ["during", "after", "original", "edit"])
def test_never_adopt_after_disk_change_or_edit(tmp_path, conflict):
    app, base, source, path, _ = setup(tmp_path)
    doc = app.sessions[1].doc
    if conflict == "during":
        app.request("receiveStart", 1, {"base": base}, source)
        app.receiving.future.result(timeout=8)
        source.write_bytes(b"external change")
        with pytest.raises(ConflictError):
            app.request("receivePoll", 1)
        assert app.receiving is None and doc.version == base and app.sessions[1].trial is None
        return
    trial = review(app, base, source)
    if conflict == "edit":
        app.request(
            "edit", 1, {"kind": "add", "args": {"name": "Local"}, "label": "Local", "base": base}
        )
    else:
        (source if conflict == "after" else path).write_bytes(b"disk change")
    previous = doc.version
    with pytest.raises(ConflictError):
        app.request("adopt", 1, {"base": doc.version, "ticket": trial["ticket"]})
    assert doc.version == previous and app.sessions[1].trial is None


@pytest.mark.parametrize("cancel", ["receiveCancel", "close"])
def test_cancel_during_worker_read_keeps_other_projects_interactive(tmp_path, monkeypatch, cancel):
    import weakref
    from concurrent.futures import CancelledError

    from impasto import layered

    app, base, source, _, _ = setup(tmp_path)
    drafts = []
    prepare = layered.prepare

    def capture(draft, *args, **kwargs):
        drafts.append(weakref.ref(draft))
        return prepare(draft, *args, **kwargs)

    monkeypatch.setattr(layered, "prepare", capture)
    entered = Event()
    gate = Event()
    original = layered.read

    def delayed(*args, **kwargs):
        entered.set()
        gate.wait(6)
        return original(*args, **kwargs)

    monkeypatch.setattr(layered, "read", delayed)
    try:
        app.request("receiveStart", 1, {"base": base}, source)
        assert entered.wait(4)
        task = app.receiving.future
        assert app.request("receivePoll", 1)["working"]
        app.request("new", 2, {"width": 40, "height": 31})
        assert app.request("sync", 2)["size"] == (40, 31)
        app.request(cancel, 1)
        assert app.receiving is None
    finally:
        gate.set()
        app.loader.shutdown()
    assert isinstance(task.exception(), CancelledError)
    assert len(drafts) == 1 and drafts[0]() is None
    if cancel != "close":
        assert app.sessions[1].doc.version == base and app.sessions[1].trial is None


def test_invalid_layer_request_does_not_elevate_source_to_native(tmp_path):
    app, base, source, path, _ = setup(tmp_path)
    for intent, file in [("project", source), ("recover", source), ("import", path)]:
        with pytest.raises(ValueError):
            app.request("openStart", 2, {"intent": intent}, file)
    source.write_bytes(b"broken")
    with pytest.raises(ValueError):
        review(app, base, source)
    assert app.receiving is None and app.sessions[1].doc.version == base
