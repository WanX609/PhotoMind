"""Run with python examples/observe.py after installing the SDK."""

from impasto import Canvas, ConflictError


def run():
    c = Canvas(2600, 1400)
    preview = c.view((800, 400, 2400, 1200), size=(800, 400))
    assert preview.to_canvas(100, 50) == (1000, 500)
    bottom = c.snapshot()
    with c.edit("Place and check"):
        preview.stroke([(100, 50)], "#ff0000", 24)
        assert bottom.sample(1000, 500) == (0, 0, 0, 0)
        assert c.sample(1000, 500) == (255, 0, 0, 255)
        assert c.read((999, 499, 1001, 501)).shape == (2, 2, 4)
    try:
        preview.stroke([(120, 50)], "black")
    except ConflictError:
        pass
    else:
        raise AssertionError("stale view was allowed to draw")
    return c


if __name__ == "__main__":
    print(run().summary())
