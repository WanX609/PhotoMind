import pytest
from impasto import Canvas
from impasto.look import look
from PIL import Image


def test_look_magnifies_without_overlay_or_edit():
    c = Canvas(20, 10)
    c.paste(Image.new("RGBA", (1, 1), "red"), (7, 4))
    before = c.version
    box = (6, 3, 10, 7)
    plain = look(c, box, size=100)
    ruled = look(c, box, size=100, grid=2)
    assert isinstance(plain, Image.Image)
    assert plain.tobytes() != ruled.tobytes()
    expected = c.image(box).resize((100, 100), Image.Resampling.NEAREST)
    for sheet in (plain, ruled):
        assert sheet.crop((292, 38, 392, 138)).tobytes() == expected.tobytes()
    assert ruled.getpixel((292, 35)) == (142, 229, 255, 255)
    assert ruled.getpixel((289, 63)) == (142, 229, 255, 255)
    assert c.version == before


def test_look_overview_and_four_details():
    c = Canvas(200, 100)
    assert look(c, size=100).size == (220, 102)
    assert look(c, *((0, 0, 1, 1),) * 4, size=100).size == (660, 304)
    with pytest.raises(ValueError):
        look(c, *((0, 0, 1, 1),) * 5)
    with pytest.raises(ValueError):
        look(c, (0, 0, 201, 2))


@pytest.mark.parametrize("kwargs", [{"size": 0}, {"size": 2049}, {"grid": -1}, {"grid": 1.5}])
def test_look_invalid_options(kwargs):
    with pytest.raises(ValueError):
        look(Canvas(10, 10), **kwargs)
