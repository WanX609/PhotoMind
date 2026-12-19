import pytest
from impasto import Canvas, ConflictError
from PIL import Image, ImageDraw


def scene():
    c = Canvas(180, 150)
    c.layer("ink")
    c.stroke([(30, 35), (103, 88)], "red", 6)
    c.ellipse(56, 53, 18, 11, "blue")
    c.stroke([(77, 79)], "green", 8)
    return c


def test_numbered_subset_and_independent_variants(tmp_path, monkeypatch):
    c = scene()
    q = c.find()
    file = tmp_path / "test.impasto"
    c.save(file)
    before = c.history(), c.read().tobytes(), file.read_bytes()
    box = (10, 12, 130, 132)
    variants = [{"translate": (12, 0)}, {"angle": 30, "origin": (56, 53)}]
    labels = []
    original = ImageDraw.ImageDraw.text

    def record(draw, xy, text, *args, **kwargs):
        if text.isdigit():
            labels.append(text)
        return original(draw, xy, text, *args, **kwargs)

    monkeypatch.setattr(ImageDraw.ImageDraw, "text", record)
    sheet = c.preview_selection(q, box, indices=[2, 0], variants=variants, max_side=120)
    assert isinstance(sheet, Image.Image) and sheet.mode == "RGBA"
    assert labels == ["2", "0"]
    assert sheet.crop((0, 22, 120, 142)) == c.image(box)
    assert sheet.crop((124, 22, 244, 142)) != c.image(box)
    for i, kwargs in enumerate(variants):
        draft = c.draft()
        draft.transform([q.ids[2], q.ids[0]], **kwargs)
        x = i * 124
        assert sheet.crop((x, 166, x + 120, 286)) == draft.image(box)
    assert before == (c.history(), c.read().tobytes(), file.read_bytes())
    assert list(tmp_path.iterdir()) == [file]


def test_numbered_preview_composes_only_the_observed_window():
    doc = Canvas(981, 305, tile_size=64)
    with doc.edit():
        for i in range(160):
            doc.stroke([(433, i), (873, i)], "#63809f", 8, brush="wet_oil")
        doc.stroke([(21, 66), (94, 124)], "#be8211", 19, brush="wet_oil")
    box = (10, 32, 147, 169)
    selection = doc.find(box)
    sheet = doc.preview_selection(
        selection, box, indices=[0], variants=[{"translate": (7, -8)}], max_side=137
    )
    assert doc.render_stats()["operations"] == 1
    # A public view still owns a complete snapshot, even outside its visible rectangle.
    full = doc.view(box, size=137)
    assert full.snapshot.sample(521, 97)[3] > 0
    assert sheet.crop((0, 22, 137, 159)) == full.image()
    other = doc.draft()
    other.transform([selection.ids[0]], translate=(7, -8))
    assert sheet.crop((282, 22, 419, 159)) == other.view(box, size=137).image()


def test_reject_stale_and_uncommitted():
    c = scene()
    q = c.find()
    with c.edit():
        with pytest.raises(RuntimeError):
            c.preview_selection(q)
        c.transform(q.ids, translate=(2, 0))
    with pytest.raises(ConflictError):
        c.preview_selection(q)


@pytest.mark.parametrize(
    "options",
    [
        {"indices": []},
        {"indices": [-1]},
        {"indices": [0, 0]},
        {"indices": [True]},
        {"indices": [3]},
        {"max_side": 1025},
        {"variants": [{}] * 5},
        {"variants": ["bad"]},
        {"box": (160, 130, 180, 150)},
    ],
)
def test_bounds(options):
    c = scene()
    with pytest.raises(ValueError):
        c.preview_selection(c.find(), **options)


def test_large_page_and_narrow_box():
    c = scene()
    for _ in range(17):
        c.stroke([(45, 60)], "red", 6)
    q = c.find(limit=17)
    with pytest.raises(ValueError):
        c.preview_selection(q)
    c.preview_selection(q, (44, 20, 46, 120), indices=range(16), max_side=96)
