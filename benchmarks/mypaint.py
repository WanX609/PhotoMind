"""Optional, isolated comparison against upstream libmypaint 1.6.1 (64px tile ABI).

Usage: python benchmarks/mypaint.py PATH_TO_LIBMYPAINT
This explicitly loads a local native library. Only supply a trusted 1.6.1 build.
No MyPaint dependency, artwork or third-party presets are bundled in the SDK.
"""

import argparse
import colorsys
import ctypes as ct
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np
from impasto import Canvas
from PIL import Image, ImageDraw, ImageFont

P, I, F = ct.c_void_p, ct.c_int, ct.c_float
W, H = 640, 192


class Request(ct.Structure):
    _fields_ = [
        ("tx", I),
        ("ty", I),
        ("readonly", I),
        ("buffer", ct.POINTER(ct.c_uint16)),
        ("context", P),
        ("thread", I),
        ("level", I),
    ]


def load_library(path):
    if os.name == "nt":
        with os.add_dll_directory(str(path.parent)):
            lib = ct.CDLL(str(path))
    else:
        lib = ct.CDLL(str(path))

    def bind(name, returns, *params):
        func = getattr(lib, "mypaint_" + name)
        func.argtypes = params
        func.restype = returns
        setattr(lib, name, func)

    bind("fixed_tiled_surface_new", P, I, I)
    bind("fixed_tiled_surface_interface", P, P)
    bind("brush_new", P)
    for name in (
        "brush_from_defaults",
        "brush_reset",
        "brush_new_stroke",
        "brush_unref",
        "surface_unref",
        "surface_begin_atomic",
    ):
        bind(name, None, P)
    bind("surface_end_atomic", None, P, ct.POINTER(I))
    bind("brush_stroke_to", I, P, P, F, F, F, F, F, ct.c_double)
    bind("brush_setting_from_cname", I, ct.c_char_p)
    bind("brush_set_base_value", None, P, I, F)
    bind("tile_request_init", None, ct.POINTER(Request), I, I, I, I)
    bind("tiled_surface_tile_request_start", None, P, ct.POINTER(Request))
    bind("tiled_surface_tile_request_end", None, P, ct.POINTER(Request))
    return lib


def stripes():
    base = np.zeros((H, W, 4), dtype="u1")
    for j, col in enumerate(("#274e73", "#539594", "#e4ce98", "#da7643", "#ad3944", "#433760")):
        base[24:168, 32 + j * 96 : 128 + j * 96] = [*bytes.fromhex(col[1:]), 255]
    return base


def reference(api, path, rgb, diameter, hardness, flow, scatter, case):
    raw = api.fixed_tiled_surface_new(W, H)
    surface = api.fixed_tiled_surface_interface(raw)
    brush = api.brush_new()
    try:
        # The fixed upstream surface starts white. Use identical transparent input
        # (or the same opaque color bars for pickup) on both sides.
        base = stripes() if case == "Pickup" else np.zeros((H, W, 4), dtype="u1")
        initial = np.rint(base.astype("f4") * (32768 / 255)).astype("u2")
        for ty in range(H // 64):
            for tx in range(W // 64):
                r = Request()
                api.tile_request_init(ct.byref(r), 0, tx, ty, 0)
                api.tiled_surface_tile_request_start(raw, ct.byref(r))
                try:
                    assert r.buffer
                    np.ctypeslib.as_array(r.buffer, (64, 64, 4))[:] = initial[
                        ty * 64 : ty * 64 + 64, tx * 64 : tx * 64 + 64
                    ]
                finally:
                    api.tiled_surface_tile_request_end(raw, ct.byref(r))
        api.brush_from_defaults(brush)
        h, s, v = colorsys.rgb_to_hsv(*(x / 255 for x in rgb))
        settings = {
            "radius_logarithmic": math.log(diameter / 2),
            "opaque": flow,
            "hardness": hardness,
            "opaque_linearize": 0,
            "dabs_per_actual_radius": 4,
            "offset_by_random": scatter * 2,
            "color_h": h,
            "color_s": s,
            "color_v": v,
        }
        if case == "Pickup":
            settings.update(smudge=1.0, smudge_length=0.91)
        if case == "Angle":
            settings.update(elliptical_dab_ratio=3.0, elliptical_dab_angle=28.0)
        for key, value in settings.items():
            k = api.brush_setting_from_cname(key.encode())
            if k < 0:
                raise ValueError(key)
            api.brush_set_base_value(brush, k, value)
        api.brush_reset(brush)
        api.brush_new_stroke(brush)
        api.surface_begin_atomic(surface)
        api.brush_stroke_to(brush, surface, *path[0][:2], 0, 0, 0, 1)
        for x, y, pressure in path:
            api.brush_stroke_to(brush, surface, x, y, pressure, 0, 0, 1 / 120)
        api.surface_end_atomic(surface, (I * 4)())
        buf = np.zeros((H, W, 4), np.uint16)
        for ty in range(H // 64):
            for tx in range(W // 64):
                r = Request()
                api.tile_request_init(ct.byref(r), 0, tx, ty, 1)
                api.tiled_surface_tile_request_start(raw, ct.byref(r))
                try:
                    assert r.buffer
                    buf[ty * 64 : ty * 64 + 64, tx * 64 : tx * 64 + 64] = np.ctypeslib.as_array(
                        r.buffer, (64, 64, 4)
                    )
                finally:
                    api.tiled_surface_tile_request_end(raw, ct.byref(r))
        a = buf.astype("f4") / 32768
        a[:, :, :3] /= np.maximum(a[:, :, 3:], 1e-8)
        return np.rint(a.clip(0, 1) * 255).astype("u1")
    finally:
        api.brush_unref(brush)
        api.surface_unref(surface)


def native(path, rgb, diameter, hardness, flow, scatter, case):
    c = Canvas(W, H)
    if case == "Pickup":
        c.write(stripes())
    c.stroke(
        path,
        rgb,
        diameter,
        flow=flow,
        hardness=hardness,
        spacing=0.125,
        scatter=scatter,
        wet=1 if case == "Pickup" else 0,
        pickup=0.09,
        aspect=1 / 3 if case == "Angle" else 1,
        angle=28 if case == "Angle" else 0,
        pressure_flow=1,
        pressure_size=0,
        seed=198,
    )
    return c.read()


def stats(a, b):
    assert np.any(a[:, :, 3] > 0) and a[0, 0, 3] == 0
    return {
        "identical_repeat": np.array_equal(a, b),
        "alpha_area": round(float(a[:, :, 3].sum() / 255), 2),
        "sha256": hashlib.sha256(a.tobytes()).hexdigest(),
    }


def difference(a, b):
    # Compare displayed premultiplied samples only where either backend contributed.
    def premult(data):
        v = data.astype("f4")
        v[:, :, :3] *= v[:, :, 3:] / 255
        return v

    support = (a[:, :, 3] > 0) | (b[:, :, 3] > 0)
    d = np.abs(premult(a) - premult(b))[support]
    return {
        "union_pixels": int(support.sum()),
        "mean_channel_delta": round(float(d.mean()), 3),
        "p95_channel_delta": round(float(np.percentile(d, 95)), 3),
        "max_channel_delta": round(float(d.max()), 3),
    }


def main():
    p = argparse.ArgumentParser()
    p.add_argument("library", type=Path)
    p.add_argument("--out", type=Path, default=Path("gallery"))
    args = p.parse_args()
    lib = load_library(args.library.resolve())
    args.out.mkdir(exist_ok=True, parents=True)
    sheet = Image.new("RGB", (1400, 1440), "#f8f6ef")
    label = ImageDraw.Draw(sheet)

    def font(n):
        try:
            return ImageFont.truetype("segoeui.ttf", n)
        except OSError:
            return ImageFont.load_default(size=n)

    report = {
        "library_sha256": hashlib.sha256(args.library.read_bytes()).hexdigest(),
        "cases": {},
        "differences": {},
    }
    for col, name in enumerate(("Impasto", "libmypaint 1.6.1")):
        label.text((49 + col * 674, 25), name, font=font(34), fill="#2f4448")
    for j, (name, hard, flow, scatter, col) in enumerate(
        [
            ("Hard edge", 0.96, 1, 0, (34, 77, 82)),
            ("Pressure", 0.53, 0.45, 0, (178, 71, 48)),
            ("Soft edge", 0.1, 0.17, 0, (69, 86, 128)),
            ("Scatter", 0.77, 0.51, 0.56, (175, 126, 46)),
            ("Low flow", 0.71, 0.08, 0, (119, 61, 98)),
            ("Angle", 0.85, 0.9, 0, (95, 122, 75)),
            ("Pickup", 0.67, 0.65, 0, (37, 80, 120)),
        ]
    ):
        path = [
            (
                65 + 510 * t,
                96 + 35 * math.sin(t * math.tau * 1.23),
                (0.06 + 0.94 * math.sin(t * math.pi) ** 1.8) if j == 1 else 1,
            )
            for t in np.linspace(0, 1, 180)
        ]
        if name == "Low flow":
            path = [
                (320 + 235 * math.sin(t), 96 + 54 * math.sin(2 * t), 1.0)
                for t in np.linspace(0, math.tau * 1.45, 540)
            ]
        params = (path, col, 42, hard, flow, scatter, name)
        y = 68 + j * 190
        rec = report["cases"][name] = {}
        images = []
        for side, draw in enumerate(
            (lambda params=params: native(*params), lambda params=params: reference(lib, *params))
        ):
            data = draw()
            images.append(data)
            rec[("impasto", "libmypaint")[side]] = stats(data, draw())
            im = Image.fromarray(data)
            sheet.paste(im, (33 + side * 674, y), im)
        report["differences"][name] = difference(*images)
        if name == "Pickup":
            for key, data in zip(("impasto", "libmypaint"), images, strict=True):
                changed = np.count_nonzero(np.any(data != stripes(), axis=2))
                rec[key]["changed_pixels"] = int(changed)
                assert changed > 100
        label.line((45, y + 185, 1355, y + 185), fill="#d6d4cc", width=1)
        label.text((700, y + 84), name, fill="#303f42", anchor="mm", font=font(18))
    label.text(
        (48, 1404),
        "Same sampled path, pressure and nominal diameter. Native brush dynamics differ.",
        font=font(17),
        fill="#566362",
    )
    sheet.save(args.out / "comparison.png")
    (args.out / "comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print({k: [d["alpha_area"] for d in v.values()] for k, v in report["cases"].items()})
    print(
        "stable repeats:",
        all(d["identical_repeat"] for v in report["cases"].values() for d in v.values()),
    )


if __name__ == "__main__":
    main()
