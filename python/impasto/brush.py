"""Portable brush definitions. Every setting that affects a stroke travels with the document."""

from __future__ import annotations

import base64
import json
import math
import re
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from operator import attrgetter
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

MODES = (
    "normal",
    "multiply",
    "screen",
    "overlay",
    "darken",
    "lighten",
    "add",
    "difference",
    "soft_light",
    "erase",
)

# Layer compositing does not expand the set of wet/dry brush recipes.
LAYER_MODES = (
    *MODES,
    "hard_light",
    "color_dodge",
    "color_burn",
    "linear_burn",
    "exclusion",
    "subtract",
    "divide",
    "hue",
    "saturation",
    "color",
    "luminosity",
)


@dataclass(frozen=True, slots=True)
class Brush:
    """A reusable tip. Angles are degrees clockwise in canvas space, spacing is in diameters.

    Pressure and speed responses, wet pickup, taper and grain are optional.
    `opacity` caps a whole stroke. `flow` controls each imprint.
    """

    shape: str = "round"
    mode: str = "normal"
    flow: float = 1.0
    opacity: float = 1.0
    hardness: float = 1.0
    spacing: float = 0.12
    aspect: float = 1.0
    angle: float = 0.0
    follow: bool = False
    pressure_size: float = 1.0
    pressure_flow: float = 0.0
    pressure_gamma: float = 1.0
    velocity: float = 0.0
    tilt: float = 0.0
    taper: float = 0.0
    scatter: float = 0.0
    jitter: float = 0.0
    grain: float = 0.0
    bristles: int = 32
    tips: int = 1
    wet: float = 0.0
    pickup: float = 0.3
    depletion: float = 0.0
    variation: float = 0.0
    secondary: tuple[int, int, int] | str | None = None
    tip_width: int = 0
    tip_height: int = 0
    tip: bytes = field(default=b"", repr=False)
    texture_width: int = 0
    texture_height: int = 0
    texture: bytes = field(default=b"", repr=False)
    pigment: float = 0.0
    pooling: float = 0.0
    relief: float = 0.0
    wicking: float = 0.0

    _ranges: ClassVar[dict] = {
        "spacing": (0.01, 8),
        "aspect": (0.02, 1),
        "angle": (-36000, 36000),
        "pressure_gamma": (0.05, 8),
        "taper": (0, 0.5),
        "scatter": (0, 6),
        "bristles": (1, 512),
        "tips": (1, 16),
        "tip_width": (0, 4096),
        "tip_height": (0, 4096),
        "texture_width": (0, 4096),
        "texture_height": (0, 4096),
    }

    def __post_init__(self):
        if self.shape not in ("round", "flat", "bristle", "fiber", "tip") or self.mode not in MODES:
            raise ValueError(f"invalid brush shape or blend mode: {self.shape}, {self.mode}")
        if not isinstance(self.follow, bool) or not all(
            isinstance(data, bytes) for data in (self.tip, self.texture)
        ):
            raise TypeError("follow must be bool and tip and texture must be bytes")
        if self.secondary is not None:
            import numpy as np
            from PIL import ImageColor

            rgb = (
                ImageColor.getrgb(self.secondary)
                if isinstance(self.secondary, str)
                else tuple(self.secondary)
            )
            if len(rgb) != 3 or not all(
                isinstance(v, (int, np.integer)) and 0 <= v <= 255 for v in rgb
            ):
                raise ValueError("secondary must be an opaque RGB color")
            object.__setattr__(self, "secondary", tuple(map(int, rgb)))
        for key, lo, hi, integer in _LIMITS:
            v = getattr(self, key)
            if integer:
                if type(v) is not int:
                    raise TypeError(f"{key} must be an integer")
            elif type(v) is not float:
                v = float(v)
                object.__setattr__(self, key, v)
            if not lo <= v <= hi:
                raise ValueError(f"{key} must be in [{lo},{hi}]")
        if self.relief and self.shape != "fiber":
            raise ValueError("relief needs a fiber brush")
        if self.wicking and self.shape != "round":
            raise ValueError("wicking needs a round brush")
        if (
            self.tip_width * self.tip_height != len(self.tip)
            or bool(self.tip) != (self.shape == "tip")
            or bool(self.tip_width) != bool(self.tip_height)
        ):
            raise ValueError("invalid tip data. Create a tip using Brush.from_tip()")
        if self.texture_width * self.texture_height != len(self.texture) or bool(
            self.texture_width
        ) != bool(self.texture_height):
            raise ValueError("invalid texture data. Use brush.with_texture()")

    @classmethod
    def preset(cls, name: str, **changes) -> Brush:
        if name not in _PRESETS:
            raise ValueError(f"Unknown preset {name!r}. Available: {', '.join(_PRESETS)}")
        value = _PRESETS[name]
        if isinstance(value, _GeneratedTip):
            value = _PRESETS[name] = value.make()
        return value.with_settings(**changes)

    def with_settings(self, **changes) -> Brush:
        """Return a modified copy without changing earlier marks."""
        return replace(self, **changes) if changes else self

    @classmethod
    def from_tip(cls, source, *, invert=False, **settings) -> Brush:
        """Read an image/array. Alpha is used when present, otherwise white deposits paint."""
        import numpy as np
        from PIL import Image, ImageOps

        if isinstance(source, (str, Path)):
            with Image.open(source) as img:
                return cls.from_tip(img, invert=invert, **settings)
        if isinstance(source, np.ndarray):
            if source.dtype != np.uint8:
                raise ValueError("tip arrays must be uint8")
            source = Image.fromarray(source)
        w, h = source.size
        if not (1 <= w <= 4096 and 1 <= h <= 4096):
            raise ValueError("tip dimensions must be 1..4096")
        if "A" in source.getbands():
            image = source.getchannel("A")
        elif "transparency" in source.info:
            image = source.convert("RGBA").getchannel("A")
        else:
            image = source.convert("L")
        if invert:
            image = ImageOps.invert(image)
        return cls(shape="tip", tip_width=w, tip_height=h, tip=image.tobytes(), **settings)

    def with_texture(self, source, *, strength=1.0, invert=False) -> Brush:
        """Tile a grayscale image in canvas space. White accepts paint, black resists it."""
        mask = type(self).from_tip(source, invert=invert)
        return replace(
            self,
            texture_width=mask.tip_width,
            texture_height=mask.tip_height,
            texture=mask.tip,
            grain=strength,
        )

    def settings(self) -> str:
        return _settings(_values(self))

    def _base_values(self):
        """Recipe shared by opacity variants, excluding full-resolution masks."""
        values = _values(self)
        return values[:_OPACITY] + (1.0,) + values[_OPACITY + 1 :]

    def _recipe_key(self):
        # Float equality alone would coalesce signed zeroes and change the
        # portable bytes used for idempotent requests.
        return (
            tuple(
                "-0" if type(v) is float and v == 0 and math.copysign(1, v) < 0 else v
                for v in self._base_values()
            ),
            self.tip,
            self.texture,
        )

    def pack(self) -> bytes:
        # Standalone files and request fingerprints retain their original bytes.
        return self._encode(_settings_map(_values(self)))

    def _pack_project(self, opacity=None) -> bytes:
        # All v1 readers fill omitted settings from the Brush constructor.
        # Keep signed zero too: request IDs depend on exact portable brush bytes.
        values = _values(self)
        if opacity is not None:
            values = values[:_OPACITY] + (opacity,) + values[_OPACITY + 1 :]
        return self._encode(
            {
                key: value
                for key, value, default in zip(_SCALARS, values, _DEFAULTS, strict=True)
                if value != default
                or (value is not default and value == 0 and math.copysign(1, value) < 0)
            }
        )

    def _encode(self, settings) -> bytes:
        return json.dumps(
            {
                "version": 3
                if self.relief or self.wicking
                else (2 if self.texture or self.secondary is not None else 1),
                "settings": settings,
                "tip": base64.b64encode(self.tip).decode("ascii"),
                **(
                    {"texture": base64.b64encode(self.texture).decode("ascii")}
                    if self.texture
                    else {}
                ),
            },
            sort_keys=True,
            separators=(",", ":"),
        ).encode()

    @classmethod
    def unpack(cls, data: bytes) -> Brush:
        return cls._from_record(json.loads(data))

    @classmethod
    def _from_record(cls, obj, masks=None) -> Brush:
        if obj["version"] not in (1, 2, 3):
            raise ValueError("unsupported brush version")
        tip = base64.b64decode(obj["tip"], validate=True)
        texture = base64.b64decode(obj.get("texture", ""), validate=True)
        if masks is not None:
            if tip:
                tip = masks.setdefault(tip, tip)
            if texture:
                texture = masks.setdefault(texture, texture)
        return cls(**obj["settings"], tip=tip, texture=texture)

    def save(self, path):
        Path(path).write_bytes(self.pack())

    @classmethod
    def load(cls, path) -> Brush:
        return cls.unpack(Path(path).read_bytes())


# Documents can contain a different brush for every mark. Resolve the static
# parts of its validation and serialization once, while checking every value.
_INTEGERS = {"tip_width", "tip_height", "texture_width", "texture_height", "tips", "bristles"}
_SCALARS = tuple(key for key in Brush.__slots__ if key not in ("tip", "texture"))
_OPACITY = _SCALARS.index("opacity")
_values = attrgetter(*_SCALARS)
_LIMITS = tuple(
    (key, *Brush._ranges.get(key, (0, 1)), key in _INTEGERS)
    for key in _SCALARS
    if key not in ("shape", "mode", "follow", "secondary")
)
# These defaults are part of the v1 file format. Change presets independently.
_DEFAULTS = _values(Brush())


@dataclass(frozen=True, slots=True, eq=False)
class _Variant:
    """Stored strokes can share all but one scalar of a validated recipe."""

    base: Brush
    opacity: float
    _full: Brush | None = field(default=None, init=False, compare=False, repr=False)

    def expand(self):
        # Inspection/editing still exposes the regular standalone Brush.
        if self._full is None:
            object.__setattr__(self, "_full", self.base.with_settings(opacity=self.opacity))
        return self._full

    def _pack_project(self):
        return self.base._pack_project(self.opacity)

    def __eq__(self, other):
        if isinstance(other, _Variant):
            return self.opacity == other.opacity and self.base == other.base
        if isinstance(other, Brush):
            return self.expand() == other
        return NotImplemented

    def __hash__(self):
        return hash(self.expand())


@dataclass(slots=True)
class _Recipe:
    base: Brush
    uses: int = 0


_OPACITY_FIELD = re.compile(rb'"opacity":([^,}]{1,32})[,}]')


class _RecipeCache:
    """One size class of recipes with up to one template per hot entry."""

    def __init__(self, masks, capacity):
        self.capacity = capacity
        self.templates = OrderedDict()

        # Keep the index small even for a file in which every setting changes.
        # typed=True distinguishes bool, float and integer fields. Preserve
        # the sign of zero as well, since it affects portable fingerprints.
        @lru_cache(maxsize=capacity, typed=True)
        def recipe(version, zeros, tip, texture, /, **settings):
            data = {"version": version, "settings": settings, "tip": tip, "texture": texture}
            return _Recipe(Brush._from_record(data, masks))

        self.recipe = recipe


class _BrushReader:
    """Share immutable recipes, samples and common floats in one verified read."""

    def __init__(self):
        self.masks = {}
        self.decode = json.JSONDecoder(parse_float=lru_cache(maxsize=128)(float)).decode
        # Most variations have a unique opacity. Don't evict the common
        # floats of other settings when decoding just that scalar.
        self.number = json.JSONDecoder().decode
        self.small = _RecipeCache(self.masks, 128)
        self.large = None

    def __call__(self, data):
        # Older files may repeat a full sampled tip with every opacity.
        # Keep their index separate so neither kind evicts the other. Bound
        # extra encoded keys and templates to four 64 KiB records each.
        if len(data) <= 8192:
            cache = self.small
        elif len(data) <= 65536:
            if self.large is None:
                self.large = _RecipeCache(self.masks, 4)
            cache = self.large
        else:
            return Brush._from_record(self.decode(data.decode("utf-8")), self.masks)
        # A template is generated by the normal writer from a validated recipe.
        # Both sides must match byte for byte. Require exactly one JSON value
        # in the gap: an extra field there must go through the full reader.
        if cache.templates:
            match = _OPACITY_FIELD.search(data)
            if match:
                key = data[: match.start(1)], data[match.end(1) :]
                base = cache.templates.get(key)
                if base is not None:
                    try:
                        value = self.number(match[1].decode("ascii"))
                    except ValueError:
                        pass
                    else:
                        if type(value) is float and 0 < value < 1:
                            return _Variant(base, value)
        obj = self.decode(data.decode("utf-8"))
        settings = obj["settings"]
        opacity = settings.get("opacity") if isinstance(settings, dict) else None
        if type(opacity) is float and 0 < opacity < 1 and settings.get("secondary") is None:
            del settings["opacity"]
            zeros = (
                ()
                # Negative exponents can underflow to -0.0 without a "-0" token.
                if b"-" not in data
                else tuple(
                    k
                    for k, v in settings.items()
                    if type(v) is float and not v and math.copysign(1.0, v) < 0
                )
            )
            recipe = cache.recipe(
                obj["version"], zeros, obj["tip"], obj.get("texture", ""), **settings
            )
            recipe.uses += 1
            # Build once per hot recipe. Short sweeps and noncanonical
            # records should not pay for repeated serialization attempts.
            if recipe.uses == 12:
                shape = recipe.base._encode(dict(settings, opacity=None))
                left, slot, right = shape.partition(b'"opacity":null')
                prefix = left + b'"opacity":'
                if slot and data.startswith(prefix) and data.endswith(right):
                    if len(cache.templates) >= cache.capacity:
                        cache.templates.popitem(last=False)
                    cache.templates[prefix, right] = recipe.base
            return _Variant(recipe.base, opacity)
        return Brush._from_record(obj, self.masks)


def _settings_map(values):
    # Preserve the original brush encoding, including which defaults are omitted.
    fields = dict(zip(_SCALARS, values, strict=True))
    for key in ("pigment", "pooling", "relief", "wicking"):
        if not fields[key]:
            del fields[key]
    if not fields["texture_width"]:
        del fields["texture_width"], fields["texture_height"]
    if fields["secondary"] is None:
        del fields["secondary"]
    return fields


@lru_cache(maxsize=256)
def _settings(values):
    # Never retain full-resolution tips or textures in the scalar cache.
    return json.dumps(_settings_map(values), sort_keys=True, separators=(",", ":"))


def _satin():
    """A soft belly with a loaded edge and continuous fine strands along the stroke."""
    import numpy as np

    y, x = np.mgrid[-1:1:96j, -1:1:48j]
    belly = np.clip(1 - x * x - y * y, 0, 1)
    ridge = np.exp(-(((y + 0.47) / 0.16) ** 2))
    fibers = 0.88 + 0.08 * np.cos(44 * y) + 0.04 * np.cos(71 * y)
    tip = np.rint(255 * belly * (0.40 + 0.58 * ridge) * fibers).astype("u1")
    return Brush.from_tip(
        tip,
        follow=True,
        spacing=0.065,
        flow=0.26,
        taper=0.16,
        pressure_size=0.7,
        pressure_flow=0.45,
        depletion=0.24,
    )


def _dry_knife():
    """A slanted blade with missing paint and a bead along one edge."""
    import numpy as np

    y, x = np.mgrid[-1:1:128j, -1:1:64j]
    rng = np.random.default_rng(27)
    load = rng.uniform(0.05, 1, (32, 1)).repeat(4, axis=0)
    load *= rng.uniform(0.1, 1, (128, 1))
    load[:5] = 1
    blade = np.clip((0.34 + load * 0.28 - abs(x - 0.32 * y)) * 10, 0, 1)
    tip = np.rint(255 * blade * load).astype("u1")
    return Brush.from_tip(
        tip,
        follow=True,
        spacing=0.085,
        flow=0.61,
        grain=0.92,
        pressure_size=0.32,
        pressure_flow=0.82,
        depletion=0.81,
        variation=0.18,
    )


def _fan():
    """Splayed tufts with a curved outer edge and individually split ends."""
    import numpy as np

    y, x = np.mgrid[-1:1:160j, -1:1:120j]
    rng = np.random.default_rng(49)
    tip = np.zeros_like(x)
    for lane in np.linspace(-1, 1, 21):
        end = 0.87 - 0.41 * lane**2 + rng.uniform(-0.09, 0.09)
        spread = (x + 1) / (end + 1)
        center = lane * (0.09 + 0.86 * spread)
        for _ in range(4):
            strand = center + spread * rng.uniform(-0.046, 0.046)
            width = rng.uniform(0.008, 0.022)
            contact = np.clip((end + rng.uniform(-0.16, 0) - x) * 20, 0, 1)
            contact *= np.clip((x + 0.95) * 2, 0, 1)
            tip = np.maximum(tip, contact * np.exp(-(((y - strand) / width) ** 2)))
    return Brush.from_tip(
        np.rint(255 * tip).astype("u1"),
        follow=True,
        flow=0.51,
        grain=0.23,
        spacing=0.16,
        pressure_size=0.45,
        pressure_flow=0.67,
        depletion=0.38,
    )


@dataclass(frozen=True)
class _GeneratedTip:
    make: Callable[[], Brush]


_PRESETS = {
    "ridged_oil": Brush(
        shape="fiber",
        follow=True,
        bristles=19,
        relief=0.78,
        spacing=0.07,
        flow=0.78,
        hardness=0.93,
        grain=0.10,
        aspect=0.83,
        pickup=0.18,
        wet=0.21,
        pigment=0.84,
        depletion=0.47,
        variation=0.07,
        pressure_size=0.51,
        pressure_flow=0.58,
    ),
    "watercolor": Brush(
        opacity=0.58,
        flow=0.32,
        spacing=0.09,
        hardness=0.65,
        wicking=0.94,
        grain=0.38,
        pressure_size=0.45,
        pressure_flow=0.49,
        pooling=0.92,
        wet=0.29,
        pigment=0.65,
        pickup=0.24,
        depletion=0.26,
    ),
    "wash": Brush(
        opacity=0.61,
        flow=0.42,
        spacing=0.105,
        hardness=0.46,
        grain=0.27,
        pressure_size=0.45,
        pressure_flow=0.5,
        pooling=0.86,
        wet=0.18,
        pigment=0.7,
        pickup=0.23,
        depletion=0.16,
    ),
    "charcoal": Brush(
        shape="flat",
        angle=52,
        aspect=0.42,
        tilt=0.82,
        hardness=0.63,
        opacity=0.78,
        grain=0.96,
        flow=0.32,
        spacing=0.23,
        jitter=0.23,
        pressure_size=0.73,
        pressure_flow=0.71,
        depletion=0.36,
    ),
    "fan": _GeneratedTip(_fan),
    "wet_push": Brush(
        shape="fiber",
        follow=True,
        aspect=0.79,
        bristles=42,
        wet=1,
        pickup=0.08,
        flow=0.58,
        spacing=0.09,
        hardness=0.74,
        pressure_size=0.42,
        pressure_flow=0.7,
    ),
    "palette_knife": Brush(
        shape="flat",
        angle=68,
        follow=True,
        aspect=0.24,
        hardness=0.99,
        flow=0.94,
        spacing=0.043,
        pressure_size=0.36,
        pressure_flow=0.6,
        wet=0.19,
        pickup=0.12,
        pigment=0.86,
        depletion=0.36,
        grain=0.14,
    ),
    "loaded_oil": Brush(
        shape="fiber",
        follow=True,
        bristles=38,
        hardness=0.96,
        spacing=0.072,
        flow=0.81,
        grain=0.12,
        variation=0.09,
        wet=0.15,
        pickup=0.21,
        pigment=0.9,
        depletion=0.29,
        pressure_size=0.71,
        pressure_flow=0.52,
    ),
    "wet_oil": Brush(
        shape="fiber",
        follow=True,
        bristles=24,
        hardness=0.68,
        spacing=0.065,
        flow=0.43,
        grain=0.08,
        variation=0.045,
        wet=0.76,
        pickup=0.14,
        pigment=0.96,
        depletion=0.34,
        pressure_size=0.55,
        pressure_flow=0.66,
    ),
    "dry_knife": _GeneratedTip(_dry_knife),
    "gouache": Brush(
        shape="fiber",
        follow=True,
        flow=0.55,
        hardness=0.58,
        aspect=0.73,
        wet=0.26,
        pigment=0.82,
        pickup=0.18,
        pressure_size=0.65,
        pressure_flow=0.42,
        taper=0.12,
        spacing=0.075,
        grain=0.18,
        variation=0.055,
        bristles=30,
    ),
    "silk": Brush(
        shape="fiber",
        follow=True,
        flow=0.44,
        hardness=0.69,
        aspect=0.62,
        spacing=0.065,
        pressure_size=0.86,
        pressure_flow=0.45,
        taper=0.17,
        grain=0.1,
        bristles=21,
        variation=0.04,
    ),
    "scumble": Brush(
        shape="bristle",
        follow=True,
        aspect=0.58,
        hardness=0.31,
        bristles=69,
        spacing=0.11,
        grain=0.70,
        flow=0.39,
        opacity=0.68,
        depletion=0.48,
        variation=0.12,
        taper=0.11,
        pressure_flow=0.6,
        pressure_size=0.42,
    ),
    "satin": _GeneratedTip(_satin),
    "glaze": Brush(
        hardness=0,
        flow=0.09,
        opacity=0.36,
        spacing=0.065,
        taper=0.14,
        pressure_size=0.35,
        pressure_flow=0.85,
    ),
    "round": Brush(),
    "soft": Brush(hardness=0.03, flow=0.21, spacing=0.14, pressure_flow=0.72),
    "airbrush": Brush(hardness=0, flow=0.075, spacing=0.07, pressure_size=0.2, pressure_flow=1),
    "ink": Brush(hardness=0.96, spacing=0.07, taper=0.11, pressure_gamma=1.3, velocity=0.12),
    "pencil": Brush(grain=0.88, flow=0.58, pressure_flow=0.8, spacing=0.24, tilt=0.7, jitter=0.07),
    "flat": Brush(shape="flat", aspect=0.39, angle=24, spacing=0.08, hardness=0.89),
    "filbert": Brush(
        shape="fiber",
        follow=True,
        aspect=0.74,
        flow=0.77,
        hardness=0.87,
        variation=0.14,
        grain=0.21,
        spacing=0.095,
        bristles=37,
        depletion=0.44,
    ),
    "dry": Brush(
        shape="fiber",
        follow=True,
        aspect=0.61,
        flow=0.62,
        hardness=0.87,
        spacing=0.16,
        grain=0.95,
        bristles=52,
        depletion=0.83,
        variation=0.23,
    ),
    "oil": Brush(
        shape="fiber",
        follow=True,
        aspect=0.8,
        hardness=0.93,
        bristles=47,
        wet=0.35,
        pickup=0.22,
        spacing=0.075,
        flow=0.73,
        grain=0.23,
        variation=0.13,
    ),
    "smudge": Brush(wet=1, pickup=0.12, flow=0.48, hardness=0.51, spacing=0.13),
    "blender": Brush(wet=1, pickup=0.85, flow=0.35, hardness=0.09, spacing=0.1),
    "scatter": Brush(scatter=1.85, jitter=0.75, spacing=0.86, tips=3, variation=0.41, aspect=0.48),
    "eraser": Brush(mode="erase", hardness=0.89),
}


# Organize the public name view by function. The values may still be lazy tip factories.
_GROUPS = {
    "paint": ("round", "soft", "flat", "airbrush", "filbert", "gouache"),
    "line": ("ink", "pencil", "charcoal"),
    "texture": ("dry", "fan", "scatter", "scumble", "satin", "silk"),
    "wash": ("watercolor", "wash", "glaze"),
    "impasto": ("oil", "loaded_oil", "wet_oil", "ridged_oil", "palette_knife", "dry_knife"),
    "blend": ("wet_push", "smudge", "blender"),
    "erase": ("eraser",),
}


def preset_groups():
    """Names by primary use. Keep uncategorized and runtime-added presets discoverable."""
    groups = {key: [n for n in names if n in _PRESETS] for key, names in _GROUPS.items()}
    known = {n for names in groups.values() for n in names}
    extra = [n for n in _PRESETS if n not in known]
    if extra:
        groups["other"] = extra
    return groups


_PRESETS = {n: _PRESETS[n] for names in preset_groups().values() for n in names}


def preset_names():
    """A live view of names in functional groups, without building bitmap tips."""
    return _PRESETS.keys()


# Match the saved tip, including texture bytes, independently of stroke opacity.
brush_key = attrgetter(*(field for field in Brush.__slots__ if field != "opacity"))


def preset_lookup(*, include_tips):
    """Map unambiguous settings to names. Do not build tips for vector-only work."""
    result = {}
    for name, brush in _PRESETS.items():
        if isinstance(brush, _GeneratedTip) and not include_tips:
            continue
        key = brush_key(Brush.preset(name))
        result[key] = None if key in result else name
    return result


if TYPE_CHECKING:
    PRESETS: dict[str, Brush]


def __getattr__(name):
    # Explicitly requesting the public dictionary still returns a normal, mutable
    # dict of Brush objects in discovery order. Engine callers need only a name.
    if name != "PRESETS":
        raise AttributeError(name)
    for key in _PRESETS:
        Brush.preset(key)
    globals()["PRESETS"] = _PRESETS
    return _PRESETS


@dataclass(frozen=True)
class Conversion:
    brush: Brush
    diameter: float
    unmapped: tuple[str, ...]
    fidelity: str = "approximate"


def import_myb(path) -> Conversion:
    """Conservatively map MyPaint JSON base values. Always report ignored dynamics."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    settings = data["settings"]

    def base(key, default):
        value = float(settings.get(key, {}).get("base_value", default))
        if not math.isfinite(value):
            raise ValueError(f"nonfinite MyPaint setting: {key}")
        return value

    used = {
        "opaque",
        "hardness",
        "dabs_per_actual_radius",
        "radius_logarithmic",
        "smudge",
        "elliptical_dab_ratio",
        "elliptical_dab_angle",
        "eraser",
    }
    ignored = [k for k in settings if k not in used]
    ignored.extend(k + ".inputs" for k in used if settings.get(k, {}).get("inputs"))
    if base("eraser", 0) not in (0, 1):
        ignored.append("fractional eraser")
    brush = Brush(
        flow=base("opaque", 1),
        hardness=base("hardness", 0.8),
        mode="erase" if base("eraser", 0) >= 0.5 else "normal",
        spacing=max(0.01, min(8, 0.5 / max(0.01, base("dabs_per_actual_radius", 3)))),
        aspect=1 / max(1, base("elliptical_dab_ratio", 1)),
        angle=base("elliptical_dab_angle", 0),
        wet=base("smudge", 0),
    )
    radius = base("radius_logarithmic", 1)
    if not -5 <= radius <= 7.6:
        raise ValueError("unsupported MyPaint radius")
    return Conversion(brush, 2 * math.exp(radius), tuple(sorted(ignored)))
