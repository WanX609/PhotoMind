import json

import numpy as np
import pytest
from impasto import Canvas, Kit, TechniqueBook
from impasto.bridge import Workspace
from impasto.cli import main


def test_publish_python_function_and_install_in_another_workspace(tmp_path):
    kit = Kit()

    @kit.tool
    def spark(c, path, color="#f39b52", *, size=7):
        """橘色高光"""
        c.stroke(path, color, size, brush="pencil", opacity=0.72)
        c.stroke(path, "#fff7e5", 2)

    book = TechniqueBook(tmp_path)
    info = kit.publish("spark", book, as_name="星芒")
    assert info["description"] == "橘色高光" and info["required"] == ["path"]
    assert info["defaults"] == ["color", "size"]
    portable = book.dump("星芒", revision=info["revision"])
    assert b"python" not in portable and b"def spark" not in portable
    root = tmp_path / "receiver"
    root.mkdir()
    other = TechniqueBook(root)
    assert other.install("new", portable)["revision"] == info["revision"]
    path = [[4, 12], [24, 27]]
    c, copy = Canvas(32, 32), Canvas(32, 32)
    spark(c, path, color="teal", size=5)
    before = copy.version
    ids = other.use(copy, "new", {"path": path, "color": "teal", "size": 5})
    np.testing.assert_array_equal(c.read(linear=True), copy.read(linear=True))
    assert len(ids) == 2 and copy.undo() == before
    with pytest.raises(FileExistsError):
        other.install("new", portable)
    with pytest.raises(ValueError, match="changed"):
        book.dump("星芒", revision="stale")


def test_published_controls_are_explicit_and_frozen(tmp_path):
    kit = Kit()

    @kit.tool
    def dots(c, *, double=True, color="navy"):
        path = [[4, 8]]
        c.stroke(path, color, 2)
        if double:
            path[0][0] = 13
            c.stroke(path, color, 3)

    @kit.tool
    def opaque(c):
        c.layer("decor")

    book = TechniqueBook(tmp_path)
    with pytest.raises(TypeError, match="fixed"):
        kit.publish("dots", book)
    with pytest.raises(AttributeError, match="portable"):
        kit.publish("opaque", book)
    with pytest.raises(ValueError, match="fixed"):
        kit.publish("dots", book, fixed={"unknown": 2})
    assert not book.catalog()
    kit.publish("dots", book, fixed={"double": True})
    data = book.describe("dots", source=True)
    assert [a["path"] for a in data["actions"]] == [[[4, 8]], [[13, 8]]]
    assert data["defaults"] == {"color": "navy"}


def test_cli_and_bridge_accept_exact_files_without_expanding_permissions(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    book = TechniqueBook(tmp_path)
    book.save("ink", [{"op": "fill", "color": "red"}])
    file = tmp_path / "techniques" / "ink.json"
    assert main(["technique", "copy", "--input", str(file)]) == 0
    assert book.dump("copy") == book.dump("ink")
    ws = Workspace(tmp_path)
    for changes in (
        {"format": "impasto.technique.2"},
        {"overwrite": True},
        {"actions": [{"op": "save", "path": "other.impasto"}]},
        {"actions": [{"op": "stroke"}]},
        {"actions": [{"op": "stroke", "path": "@path", "brush_file": "local.brush"}]},
    ):
        with pytest.raises(ValueError):
            ws.create("techniques/bad.json", actions=json.loads(file.read_bytes()) | changes)
    with pytest.raises(ValueError, match="128 KiB"):
        book.install("huge", b"x" * 131073)
    assert not (tmp_path / "techniques" / "bad.json").exists()


def test_composition_publishes_only_referenced_mark_aliases(tmp_path):
    kit = Kit()

    @kit.tool
    def ink(c, path, color):
        return c.stroke(path, color, 5)

    @kit.tool
    def outline(c, path, color="navy"):
        source = ink(c, path, color)
        c.follow_stroke(source, "gold", 2, offset=3)

    book = TechniqueBook(tmp_path)
    kit.publish("outline", book)
    steps = book.describe("outline", source=True)["actions"]
    assert steps[1]["source"] == "$" + steps[0]["as"] and "as" not in steps[1]
    path = [[3, 3], [22, 10], [28, 28]]
    direct = Canvas(32, 32)
    outline(direct, path)
    portable = Canvas(32, 32)
    assert len(book.use(portable, "outline", {"path": path})) == 2
    np.testing.assert_array_equal(portable.read(), direct.read())


def test_draft_checks_aliases_without_installing(tmp_path):
    paint = {"op": "fill", "color": "@ink", "as": "fill"}
    info = TechniqueBook.prepare([paint])
    assert info["required"] == ["ink"]
    assert TechniqueBook.resolve([paint], params={"ink": "teal"})[0]["color"] == "teal"
    with pytest.raises(ValueError, match="alias"):
        TechniqueBook.prepare([paint, paint])
    assert not (tmp_path / "techniques").exists()
