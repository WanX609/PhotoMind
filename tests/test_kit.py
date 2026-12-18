import pytest
from impasto import Canvas, Kit


def test_discovery_is_local_and_preserves_signature():
    kit = Kit()

    @kit.tool
    def snow(c, *, count=10):
        """Place flakes."""

    @kit.tool
    def rain(c):
        pass

    assert kit.names() == ["rain", "snow"]
    assert kit.describe("snow") == "snow(c, *, count=10)\nPlace flakes."
    assert kit.describe("rain") == "rain(c)"
    assert kit.catalog() == f"{__name__}.rain(c)\n{__name__}.snow(c, *, count=10)  Place flakes."
    assert Kit().catalog() == ""
    with pytest.raises(KeyError):
        Kit().call("rain", Canvas(16, 16))
    with pytest.raises(ValueError, match="duplicate"):
        kit.tool(rain)


def test_kit_can_filter_many_tools_before_reading_signatures():
    kit = Kit()
    for i in range(40):

        def draw(c):
            raise AssertionError("discovery must not invoke the tool")

        draw.__name__ = f"rock_{i:02d}"
        draw.__doc__ = "岸边岩石" if i < 20 else "林间碎石"
        kit.tool(draw)
    assert kit.names("rock 岸边", limit=2) == ["rock_00", "rock_01"]
    assert len(kit.names("林间")) == 20
    assert len(kit.catalog("ROCK", limit=5).splitlines()) == 5
    assert kit.catalog("fish") == ""
    with pytest.raises(ValueError):
        kit.names(" ")
    with pytest.raises(ValueError):
        kit.catalog(limit=0)


def test_direct_and_named_calls_are_undoable():
    kit = Kit()

    @kit.tool
    def pair(c, *, name):
        layer = c.layer(name)
        c.stroke([(4, 5), (10, 8)])
        c.stroke([(5, 6), (11, 9)])
        return layer

    c = Canvas(16, 16)
    before = c.version
    layer = kit.call("pair", c, name="Rain")
    assert len(c.operations(layer)) == 2
    assert c.history()[-1]["label"] == "pair"
    assert c.undo() == before
    pair(c=c, name="Snow")
    assert c.undo() == before


def test_outer_edit_and_trial_own_the_transaction():
    kit = Kit()

    @kit.tool
    def mark(c):
        c.stroke([(3, 3), (6, 6)])

    c = Canvas(16, 16)
    before = c.version
    c.try_edit(mark)
    assert c.version == before and not c.operations()
    with c.edit("Storm"):
        mark(c)
        kit.call("mark", c)
    assert len(c.operations()) == 2
    assert c.history()[-1]["label"] == "Storm"
    assert c.undo() == before


def test_exception_rolls_back():
    kit = Kit()

    @kit.tool
    def fail(c):
        c.stroke([(3, 3), (6, 6)])
        raise RuntimeError("failed")

    c = Canvas(16, 16)
    before = c.version
    with pytest.raises(RuntimeError, match="failed"):
        fail(c)
    assert c.version == before and not c.operations()


def test_reject_deferred_execution():
    def lazy(c):
        yield c.stroke([(3, 3), (6, 6)])

    with pytest.raises(TypeError, match="synchronous"):
        Kit().tool(lazy)


def test_field_kit_can_be_reused_and_reopened_without_loading_tools(tmp_path):
    from examples.landscape_kit import kit, reflection, spruce

    c = Canvas(320, 240)
    assert kit.names() == ["reflection", "spruce"]
    assert kit.catalog().count("examples.landscape_kit.") == 2
    spruce(c, 146, 146, 130, seed=73)
    tree = c.version
    reflection(c, 146, 151, 70, 76, "#2a446d", seed=73)
    with pytest.raises(ValueError):
        reflection(c, 146, 151, 70, float("inf"), "red")
    assert len(c.operations()) == 438
    path = tmp_path / "example.impasto"
    c.save(path)
    d = Canvas.open(path)
    assert d.image() == c.image()
    assert d.undo() == tree
    assert len(d.operations()) == 365
    kit.call("reflection", d, 146, 151, 70, 76, "#2a446d", seed=73)
    assert d.image() == c.image()
