"""A wrong result can agree with another build using the same algorithm."""

import pytest

from benchmarks.first_edit import verify


def record(checks, mode, case=0, **result):
    verify(checks, dict(case=case, mode=mode, run=0, input="source", **result))


def test_second_preview_cannot_drift_even_if_both_builds_agree():
    checks = {}
    first = {"pixels": "original", "size": [384, 256], "changes": None}
    record(checks, "preview", samples=[first, first])
    with pytest.raises(ValueError, match="repeated preview"):
        record({}, "preview", samples=[first, dict(first, pixels="other")])


def test_edited_views_must_agree_with_and_without_prior_crops():
    checks = {}
    record(checks, "full", cold={"pixels": "base"})
    record(checks, "full", case=1, cold={"pixels": "other"})

    def edit(mode, base="base", top="new"):
        frames = {"cold": {"pixels": base}, "top": {"pixels": top}}
        if mode == "reuse":
            frames["top_crop"] = {"pixels": "region"}
        record(checks, mode, reuse={"frames": frames})

    with pytest.raises(ValueError, match="linear.cold"):
        edit("reuse", base="wrong")
    edit("direct")
    edit("reuse")
    with pytest.raises(ValueError, match="linear.top"):
        edit("reuse", top="wrong")


def test_cancel_reopen_matches_clean_display_not_linear_or_trial_images():
    checks = {}
    view = {"size": [320, 240], "pixels": "preview"}
    record(checks, "cancel", cancel=view)
    record(checks, "full", cold={"pixels": "linear"})
    edit = dict(view, icons=[], tracks={}, count=0, timeline="track", frames=[])
    record(checks, "editor", editor=edit)
    for mode in ("local", "middle"):
        record(checks, mode, samples=[dict(view, pixels=mode, changes=[])])
    with pytest.raises(ValueError, match="display"):
        record(checks, "editor", editor=dict(edit, pixels="wrong"))
    with pytest.raises(ValueError, match="recording"):
        record(checks, "editor", editor=dict(edit, count=9))
    with pytest.raises(ValueError, match="local"):
        record(checks, "local", samples=[dict(view, changes=[])])
