"""Compare sibling edits without publishing them to the original document."""

from PIL import Image, ImageDraw

from .canvas import _view_size
from .drawing import _box
from .look import _panel


def valid_name(name):
    return (
        isinstance(name, str)
        and 1 <= len(name) <= 48
        and name.strip() == name
        and name.isprintable()
    )


def load_choices(entries, history):
    """Read the optional trial index in display order, independently of history titles."""
    if not isinstance(entries, list) or not 2 <= len(entries) <= 4:
        raise ValueError("invalid trial index")
    choices = {}
    for entry in entries:
        if not isinstance(entry, list) or len(entry) != 2:
            raise ValueError("invalid trial entry")
        name, key = entry
        if (
            not valid_name(name)
            or name in choices
            or not isinstance(key, str)
            or key not in history
            or key in choices.values()
        ):
            raise ValueError("invalid trial name or revision")
        choices[name] = key
    parents = {history[key].parent for key in choices.values()}
    if None in parents or len(parents) != 1:
        raise ValueError("trial choices need a common parent")
    return choices


def compare(canvas, choices, box, size, keep, label):
    if not 2 <= len(choices) <= 4 or not all(
        valid_name(k) and callable(fn) for k, fn in choices.items()
    ):
        raise ValueError("supply 2..4 named paint functions (names of 1..48 printable characters)")
    if type(size) is not int or not 1 <= size <= 2048:
        raise ValueError("size must be 1..2048")
    area = _box(box, canvas.size)
    w, h = _view_size(area, size)
    cols = 2 if len(choices) == 3 else 3
    rows = (len(choices) + cols) // cols
    step = max(w, 96) + 6
    sheet = Image.new("RGBA", (cols * step - 6, rows * (h + 27) - 4), "#1a212c")
    draw = ImageDraw.Draw(sheet)

    # The number always matches insertion order, even without fonts for a given script.
    def panel(index, title, snapshot):
        x, y = index % cols * step, index // cols * (h + 27)
        if not title.isascii() or draw.textlength(title) > step - 12:
            title = f"#{index}"
        draw.text((x + 3, y + 4), title, fill="#e5edf8")
        sheet.paste(_panel(snapshot, area, (w, h), "color"), (x + (step - 6 - w) // 2, y + 23))

    panel(0, "Original", canvas.snapshot())
    d = canvas.draft()
    for i, (name, paint) in enumerate(choices.items(), 1):
        if i > 1:
            d.undo()
        d._selection = canvas._selection
        with d.edit(name if label == "Trial" else f"{label} · {name}"):
            paint(d)
        d._choices[name] = d.version
        panel(i, f"#{i}  {name}", d.snapshot())
    sheet.info["choices"] = list(choices)
    if keep is not None:
        d.save(keep)
    return sheet


def select(canvas, candidate, choice):
    """Select a single direct child. Branches already present in the source aren't trials."""
    from .document import ConflictError

    change = candidate._history[candidate.version]
    if candidate.size != canvas.size or change.parent != canvas.version:
        raise ConflictError("trial is not a direct edit of the current revision")
    if change.id in candidate._choices.values():
        if choice is None:
            raise ValueError("multiple candidates, supply choice by name")
        if not isinstance(choice, str) or choice not in candidate._choices:
            raise ValueError("choice must name a saved trial")
        key = candidate._choices[choice]
        if key in canvas._history:
            raise ConflictError("trial is already in this project")
        return candidate._history[key]
    # Legacy trials have only revision labels.
    siblings = [
        r
        for r in candidate._history.values()
        if r.parent == canvas.version and r.id not in canvas._history
    ]
    if choice is None:
        if len(siblings) > 1:
            raise ValueError("multiple candidates, supply choice by name")
        return change
    matches = [r for r in siblings if r.label == choice]
    if len(matches) != 1:
        raise ValueError("choice must name a unique trial of this revision")
    return matches[0]
