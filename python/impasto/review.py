"""Optional reviewed handoffs. The work file is a normal, independently editable project."""

from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path

from .canvas import Canvas, Snapshot
from .files import is_project, publish
from .model import ConflictError, _box, uid
from .storage import check_continuation, working_copy


def _encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _text(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or "\0" in value:
        raise ValueError(f"expected 1..{limit} characters")
    return value.strip()


def _items(value, limit=16):
    if not isinstance(value, (tuple, list)) or len(value) > limit:
        raise ValueError(f"expected at most {limit} entries")
    return value


def _scope(doc, *, task, layers=(), within=None, protect=(), notes=()):
    def rect(value):
        if not all(type(v) is int for v in _items(value, 4)):
            raise ValueError("use integer canvas coordinates")
        return _box(value, doc.size)

    for key in _items(layers, 64):
        if not isinstance(key, str) or key not in doc._state.nodes:
            raise ValueError("use a paint layer ID from the original revision")
        doc._node(key, write=True, paint=True)
    if len(set(layers)) != len(layers):
        raise ValueError("duplicate layer ID")
    comments = []
    for note in _items(notes):
        if not isinstance(note, dict) or note.keys() != {"box", "text"}:
            raise ValueError("a note requires box and text")
        comments.append({"box": rect(note["box"]), "text": _text(note["text"], 500)})
    return {
        "task": _text(task, 2000),
        "layers": list(layers),
        "within": None if within is None else rect(within),
        "protect": [rect(value) for value in _items(protect)],
        "notes": comments,
    }


def _source(path):
    path = Path(path).resolve(strict=True)
    if not is_project(path):
        raise ValueError("expected a native project")
    return path


def issue(source, base, *, task, layers=(), within=None, protect=(), notes=()):
    """Start at a saved head. Empty layers permits all unlocked layers, boxes are LTRB."""
    path = _source(source)
    return issue_saved(
        Canvas.open(path),
        path,
        base,
        task=task,
        layers=layers,
        within=within,
        protect=protect,
        notes=notes,
    )


def issue_saved(doc, source, base, **options):
    doc._idle()
    if doc.version != base or source not in doc._file_versions:
        raise ConflictError("save and synchronize the requested revision first")
    scope = _scope(doc, **options)
    data = _encode(
        {
            "format": "photomind.review.1",
            "id": uid(),
            "document": doc._doc_id,
            "base": base,
            "save": doc._file_versions[source].token,
            "scope": scope,
        }
    )
    # The name binds a particular brief to its work copy, including after a restart.
    # No paths from the brief are ever followed. Publish the receipt last.
    work = source.with_name("review-" + sha256(data).hexdigest()[:32] + ".photomind")
    request = work.with_suffix(".review.json")
    working_copy(doc, source, work)
    publish(request, lambda f: f.write(data), False)
    brief = (
        "PhotoMind • Edit and save only the working project below. Keep the original "
        "and review JSON unchanged. Recheck revision before editing. Save completed "
        "steps (Python: doc.autosave(work_path) and group strokes with doc.edit). "
        "Return the saved file and a change summary for review.\n"
        "Boxes: canvas pixels [left, top, right, bottom), origin top left. "
        "layers: allowed IDs (empty = all unlocked). within: edit only inside. "
        "protect: no changes here. notes: annotations.\n"
        + _encode(dict(project=work.name, revision=base, size=doc.size, **scope)).decode()
    )
    return {"project": str(work), "request": str(request), "brief": brief, "revision": base}


def _request(doc, source, work):
    request = work.with_suffix(".review.json")
    if request.is_symlink() or not request.is_file() or request.stat().st_nlink != 1:
        raise ConflictError("missing or linked review request")
    with request.open("rb") as stream:
        data = stream.read(65537)
    digest = sha256(data).hexdigest()
    if len(data) > 65536 or work.name != "review-" + digest[:32] + ".photomind":
        raise ConflictError("work file and review request no longer match")
    record = json.loads(data)
    if (
        record["format"] != "photomind.review.1"
        or record["document"] != doc._doc_id
        or record["base"] != doc.version
        or record["save"] != doc._file_versions[source].token
    ):
        raise ConflictError("original changed since handoff, keep both files and review again")
    return digest, _scope(doc, **record["scope"])


def _guard_regions(before, after, scope, errors, delta=None):
    if scope["within"] and (delta or before.changes(after, within=scope["within"]))["outside"]:
        errors.add("outside")
    for box in scope["protect"]:
        if before.changes(after, box=box)["count"]:
            errors.add("protected")
            break


def _check(doc, candidate, scope):
    """Check final editable content, including hidden paint underneath masks and other layers."""
    a, b = doc._state, candidate._state
    if a.size != b.size:
        raise ConflictError("review requires the original canvas dimensions")
    report = candidate.edit_report(doc.version, within=scope["within"])
    changed = {row["id"] for row in report["layers"]}
    errors = set()
    spatial = bool(scope["within"] or scope["protect"])
    limited = spatial or bool(scope["layers"])
    if (a.ppi, a.composite_space, a.channel_depth, a.attachments) != (
        b.ppi,
        b.composite_space,
        b.channel_depth,
        b.attachments,
    ):
        errors.add("settings")
    if scope["layers"] and not changed.issubset(scope["layers"]):
        errors.add("layer")
    if limited and a.tags != b.tags:
        errors.add("tags")
    structure = (
        a.roots != b.roots
        or a.nodes.keys() != b.nodes.keys()
        or any(a.nodes[k].children != b.nodes[k].children for k in changed)
    )
    if limited and structure:
        errors.add("structure")
    if structure and any(node.locked for node in a.nodes.values()):
        errors.add("locked")
    if scope["protect"]:
        _guard_regions(
            candidate.snapshot(revision=doc.version),
            candidate.snapshot(),
            scope,
            errors,
            report["pixels"],
        )
    elif report["pixels"].get("outside"):
        errors.add("outside")
    renderer = candidate._renderer

    def raw(layer):
        return Snapshot(renderer.layer(layer).fork(), layer.id, doc.size, renderer.parallel)

    for key in changed & a.nodes.keys():
        try:
            old = doc._node(key, write=True)
        except PermissionError:
            errors.add("locked")
            continue
        if not spatial or structure:
            continue
        new = b.nodes[key]
        # A new mask or a global blend adjustment can hide a later out-of-scope edit.
        if replace(old, blocks=[]) != replace(new, blocks=[]):
            errors.add("masked")
            continue
        _guard_regions(raw(old), raw(new), scope, errors)
    return {
        **report,
        "changed": bool(changed or structure or a.tags != b.tags or errors),
        "violations": sorted(errors),
    }


def prepare(doc, source, work, *, check=None):
    """Validate first, then flatten only the history of this round into a direct child."""
    doc._idle()
    work = Path(work).absolute()
    if work.is_symlink() or work.resolve() == source:
        raise ConflictError("expected an independent review copy")
    work = work.resolve(strict=True)
    digest, scope = _request(doc, source, work)
    candidate, proof = check_continuation(doc, source, work, cache_mb=doc._renderer.budget / 2**20)
    candidate = candidate or doc
    candidate._renderer.check = check
    if check:
        check()
    steps, key = 0, candidate.version
    while key != doc.version:
        steps += 1
        key = candidate._history[key].parent
    report = _check(doc, candidate, scope)
    report.update(
        base=doc.version,
        revision=candidate.version,
        steps=steps,
        task=scope["task"],
        notes=scope["notes"],
        allowed=scope["layers"],
        within=scope["within"],
        protect=scope["protect"],
        ticket=None,
    )
    if report["changed"] and not report["violations"]:
        report["ticket"] = sha256(_encode([digest, *proof])).hexdigest()
    return report, candidate


def stage(doc, candidate, task):
    """Discard unreviewed branches and intermediate revisions, never their working file."""
    draft = doc.draft()
    with draft.edit("Review · " + " ".join(task.split())[:64], base=doc.version):
        draft._state = candidate._state.clone()
    draft._renderer.reuse(candidate._renderer, candidate._state, draft._state)
    return draft


def inspect(source, project, *, preview=None):
    """Return structural and RGBA8 changes. Optionally save a before/after PNG."""
    path = _source(source)
    doc = Canvas.open(path)
    report, candidate = prepare(doc, path, project)
    if preview is not None:
        dest = Path(preview)
        if dest.suffix.lower() != ".png":
            raise ValueError("expected a .png comparison path")
        image = candidate.review_versions([doc.version, candidate.version], max_side=960)
        publish(dest, lambda f: image.save(f, "PNG"), False)
    return report


def accept(source, project, ticket):
    """Recheck the exact proposal and commit it with the existing delayed-write guard."""
    path = _source(source)
    doc = Canvas.open(path)
    report, candidate = prepare(doc, path, project)
    if not report["ticket"] or ticket != report["ticket"]:
        raise ConflictError("missing, blocked or stale review, inspect the work file again")
    draft = stage(doc, candidate, report["task"])
    doc._file_versions[path] = candidate._file_versions[path]
    doc.accept(draft)
    doc.save(path)
    return doc.summary()
