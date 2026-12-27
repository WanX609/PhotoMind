"""Compare sibling edits without publishing them to the original document."""

from PIL import Image, ImageDraw

from .canvas import _view_size
from .document import ConflictError
from .drawing import _box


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
    def panel(index, title, doc):
        x, y = index % cols * step, index // cols * (h + 27)
        if not title.isascii() or draw.textlength(title) > step - 12:
            title = f"#{index}"
        draw.text((x + 3, y + 4), title, fill="#e5edf8")
        visible = _box(box, doc.size)
        snapshot = doc._snapshot(visible if box is not None else None)
        ratio = min(w / (visible[2] - visible[0]), h / (visible[3] - visible[1]))
        pw, ph = (
            (w, h)
            if visible == area
            else (
                max(1, round((visible[2] - visible[0]) * ratio)),
                max(1, round((visible[3] - visible[1]) * ratio)),
            )
        )
        sheet.paste(
            snapshot._scaled(visible, (pw, ph)), (x + (step - 6 - pw) // 2, y + 23 + (h - ph) // 2)
        )

    panel(0, "Original", canvas)
    d = canvas.draft()
    for i, (name, paint) in enumerate(choices.items(), 1):
        if i > 1:
            d.undo()
        d._selection = canvas._selection
        with d.edit(name if label == "Trial" else f"{label} · {name}"):
            paint(d)
        d._choices[name] = d.version
        panel(i, f"#{i}  {name}", d)
    sheet.info["choices"] = list(choices)
    if keep is not None:
        d.save(keep)
    return sheet


def select(canvas, candidate, choice):
    """Select a single direct child. Branches already present in the source aren't trials."""
    change = candidate._history[candidate.version]
    if (
        change.parent != canvas.version
        or candidate._history[change.parent].state.size != canvas.size
    ):
        raise ConflictError(
            "trial is not a direct edit of the current revision. "
            "To switch saved choices pass replace=the previous choice name."
        )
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


def switch(canvas, candidate, previous, choice):
    """Replace the differing layers only. Never infer membership from names, order or RGB."""
    names = candidate._choices
    if (
        not isinstance(previous, str)
        or not isinstance(choice, str)
        or previous == choice
        or previous not in names
        or choice not in names
    ):
        raise ValueError("replace and choice must name two different saved trials")
    prior = candidate._history[names[previous]]
    target = candidate._history[names[choice]]
    ancestor = canvas._history[canvas.version].parent
    while ancestor is not None and ancestor != prior.parent:
        ancestor = canvas._history[ancestor].parent
    if ancestor is None:
        raise ConflictError("trial base is not an ancestor of the current revision")

    old, new, live = prior.state, target.state, canvas._state
    if old.size != live.size or old.ppi != live.ppi:
        raise ConflictError("canvas settings changed after this trial")
    if old.size != new.size:
        if (
            live.roots != old.roots
            or live.tags != old.tags
            or live.attachments != old.attachments
            or any(not node.matches(live.nodes.get(key)) for key, node in old.nodes.items())
        ):
            raise ConflictError("switch canvas size before making further edits")
        return target.label, new.clone()
    # Only accept independent later roots above the entire original stack. A new
    # clipping layer might silently end up clipped to a different base.
    n = len(old.roots)
    later = live.roots[n:]
    if live.roots[:n] != old.roots or (later and live.nodes[later[0]].clip):
        raise ConflictError("keep later additions in independent layers above the trial")
    merged = new.clone()
    for key, before in old.nodes.items():
        current = live.nodes.get(key)
        if current is None or current.children != before.children:
            raise ConflictError(f"layer tree changed at {before.name!r}")
        if before.matches(new.nodes.get(key)):
            merged.nodes[key] = current.clone()
        else:
            canvas._node(key, write=True)
            if not before.matches(current):
                raise ConflictError(f"later changes on trial layer {before.name!r}")
    merged.roots.extend(later)
    for key, node in live.nodes.items():
        if key not in old.nodes:
            if key in merged.nodes:
                raise ConflictError("trial layer ID already exists")
            merged.nodes[key] = node.clone()
    if live.active != old.active and live.active in merged.nodes:
        merged.active = live.active

    merged.tags = _merge_fields("tag", old.tags, new.tags, live.tags)
    merged.attachments = _merge_fields(
        "attachment", old.attachments, new.attachments, live.attachments
    )
    refs = {key for ids in merged.tags.values() for key in ids}
    if refs and refs.difference(canvas._locations(refs, state=merged, missing=True)):
        raise ConflictError("a later tag references a mark removed by this choice")
    return target.label, merged


def _merge_fields(kind, old, new, live):
    if old == live:
        return new
    merged = new.copy()
    for key in old.keys() | live.keys():
        after = live.get(key)
        if after == old.get(key):
            continue
        if new.get(key) != old.get(key) and new.get(key) != after:
            raise ConflictError(f"later changes to trial {kind} {key!r}")
        if after is None:
            merged.pop(key, None)
        else:
            merged[key] = after
    return merged
