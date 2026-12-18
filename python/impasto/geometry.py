"""Pure standard-library geometry helpers for 2D paths."""

from __future__ import annotations

import itertools
import math
import re
from bisect import bisect_left
from collections.abc import Iterable, Sequence
from numbers import Real

Point = tuple[float, float]

MAX_OUTPUT_POINTS = 100_000
MAX_SMOOTH_ITERATIONS = 20


def _real(value: object, name: str) -> float:
    """Return a finite float or raise TypeError/ValueError."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise TypeError(f"{name} must be a real number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} must be finite") from exc
    if not math.isfinite(number):
        raise ValueError(f"{name} must be finite")
    return number


def _pair(value: object, name: str) -> Point:
    """Validate a two-number point and return it as floats."""
    if isinstance(value, (str, bytes)):
        raise TypeError(f"{name} must be a pair of real numbers")
    try:
        x, y = value  # type: ignore[misc]
    except TypeError as exc:
        raise TypeError(f"{name} must be a pair of real numbers") from exc
    except ValueError as exc:
        raise ValueError(f"{name} must have exactly two coordinates") from exc
    return _real(x, f"{name}[0]"), _real(y, f"{name}[1]")


def _path(path: Iterable[Sequence[float]]) -> list[Point]:
    """Validate an iterable of points and return a copied list."""
    if isinstance(path, (str, bytes)):
        raise TypeError("path must be an iterable of points")
    try:
        raw_points = list(path)
    except TypeError as exc:
        raise TypeError("path must be an iterable of points") from exc
    return [_pair(raw, f"path[{index}]") for index, raw in enumerate(raw_points)]


def _count(value: object, name: str, minimum: int, maximum: int) -> int:
    """Validate an integer count within an inclusive range."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an integer")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    if value > maximum:
        raise ValueError(f"{name} must be at most {maximum}")
    return value


def _finite_point(x: float, y: float, context: str) -> Point:
    """Return a point if both coordinates are finite, else raise ValueError."""
    if not (math.isfinite(x) and math.isfinite(y)):
        raise ValueError(f"{context} produced a non-finite coordinate")
    return x, y


def _blend(
    left: Point,
    right: Point,
    left_weight: float,
    right_weight: float,
    context: str,
) -> Point:
    """Return a finite weighted combination of two points."""
    x = left_weight * left[0] + right_weight * right[0]
    y = left_weight * left[1] + right_weight * right[1]
    return _finite_point(x, y, context)


def _bezier_at(
    p0: Point,
    p1: Point,
    p2: Point,
    p3: Point,
    t: float,
) -> Point:
    """Evaluate a cubic Bezier at parameter t using de Casteljau."""
    u = 1.0 - t
    p01 = _blend(p0, p1, u, t, "cubic")
    p12 = _blend(p1, p2, u, t, "cubic")
    p23 = _blend(p2, p3, u, t, "cubic")
    p012 = _blend(p01, p12, u, t, "cubic")
    p123 = _blend(p12, p23, u, t, "cubic")
    return _blend(p012, p123, u, t, "cubic")


def cubic(
    p0: Sequence[float],
    p1: Sequence[float],
    p2: Sequence[float],
    p3: Sequence[float],
    steps: int = 32,
) -> list[Point]:
    """Sample a cubic Bezier curve with both endpoints included.

    Returns ``steps + 1`` points for parameter values from 0 to 1.
    """
    start = _pair(p0, "p0")
    control1 = _pair(p1, "p1")
    control2 = _pair(p2, "p2")
    end = _pair(p3, "p3")
    segments = _count(steps, "steps", 1, MAX_OUTPUT_POINTS - 1)
    if segments == 1:
        return [start, end]
    points = [start]
    for index in range(1, segments):
        points.append(_bezier_at(start, control1, control2, end, index / segments))
    points.append(end)
    return points


_TOKEN = re.compile(r"[MLCQZ]|[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|[^,\s]")


def path(data: str, *, steps: int = 16) -> list[Point]:
    """Sample one absolute M/L/Q/C/Z contour as points, for either a brush or a fill."""
    if not isinstance(data, str):
        raise TypeError("path data must be a string")
    steps = _count(steps, "steps", 1, MAX_OUTPUT_POINTS - 1)
    tokens = (m.group() for m in _TOKEN.finditer(data))
    if next(tokens, None) != "M":
        raise ValueError("start a single absolute contour with M")

    def coordinate(token):
        if token == "M":
            raise ValueError("second M starts another contour. Use a separate path")
        if token and token.isalpha() and token not in ("L", "Q", "C", "Z"):
            raise ValueError(f"unsupported command {token!r}. Use absolute M/L/Q/C/Z")
        if token is None or token.isalpha():
            raise ValueError("expected a coordinate pair in M/L/Q/C/Z path")
        try:
            return float(token)
        except ValueError as exc:
            raise ValueError(f"invalid path coordinate {token!r}") from exc

    def xy(first=None):
        x = coordinate(next(tokens, None) if first is None else first)
        return _finite_point(x, coordinate(next(tokens, None)), "path")

    points = [xy()]
    command = "L"
    for token in tokens:
        if token == "Z":
            if next(tokens, None) is not None:
                raise ValueError("Z must end the contour")
            if points[-1] != points[0]:
                if len(points) >= MAX_OUTPUT_POINTS:
                    raise ValueError("too many path points")
                points.append(points[0])
            break
        if token in ("L", "Q", "C"):
            command = token
            token = None
        if len(points) + (1 if command == "L" else steps) > MAX_OUTPUT_POINTS:
            raise ValueError("too many path points")
        first = xy(token)
        if command == "L":
            points.append(first)
        elif command == "C":
            points.extend(cubic(points[-1], first, xy(), xy(), steps)[1:])
        else:
            end = xy()
            a = _blend(points[-1], first, 1 / 3, 2 / 3, "quadratic")
            b = _blend(end, first, 1 / 3, 2 / 3, "quadratic")
            points.extend(cubic(points[-1], a, b, end, steps)[1:])
    return points


def resample(path: Iterable[Sequence[float]], spacing: float) -> list[Point]:
    """Resample a polyline at equal arc-length intervals, keeping both ends.

    The actual spacing is ``total_length / ceil(total_length / spacing)`` and
    is therefore at most ``spacing``. A zero-length path returns one point.
    """
    points = _path(path)
    step = _real(spacing, "spacing")
    if step <= 0.0:
        raise ValueError("spacing must be positive")
    if not points:
        return []
    if len(points) == 1:
        return [points[0]]

    cumulative = [0.0]
    for previous, current in itertools.pairwise(points):
        segment = math.hypot(
            current[0] - previous[0],
            current[1] - previous[1],
        )
        cumulative.append(cumulative[-1] + segment)
    total = cumulative[-1]
    if not math.isfinite(total):
        raise ValueError("path length must be finite")
    if total == 0.0:
        return [points[0]]

    ratio = total / step
    if not math.isfinite(ratio):
        raise ValueError(f"resampled path would exceed {MAX_OUTPUT_POINTS} points")
    tolerance = 1e-12 * max(1.0, ratio)
    segments = max(1, math.ceil(ratio - tolerance))
    if segments + 1 > MAX_OUTPUT_POINTS:
        raise ValueError(f"resampled path would exceed {MAX_OUTPUT_POINTS} points")

    result = [points[0]]
    for index in range(1, segments):
        target = min(total, total * index / segments)
        upper = bisect_left(cumulative, target)
        if upper >= len(cumulative):
            upper = len(cumulative) - 1
        if cumulative[upper] == target:
            result.append(points[upper])
            continue
        lower = upper - 1
        segment_length = cumulative[upper] - cumulative[lower]
        fraction = (target - cumulative[lower]) / segment_length
        result.append(
            _blend(
                points[lower],
                points[upper],
                1.0 - fraction,
                fraction,
                "resample",
            )
        )
    result.append(points[-1])
    return result


def smooth(
    path: Iterable[Sequence[float]],
    iterations: int = 1,
) -> list[Point]:
    """Smooth a polyline with endpoint-preserving Chaikin subdivision.

    Each iteration doubles the segment count for paths with at least three
    points; shorter paths are returned unchanged.
    """
    points = _path(path)
    rounds = _count(iterations, "iterations", 0, MAX_SMOOTH_ITERATIONS)
    if rounds == 0 or len(points) < 3:
        return points

    projected = len(points)
    for _ in range(rounds):
        projected *= 2
        if projected > MAX_OUTPUT_POINTS:
            raise ValueError(f"smooth output would exceed {MAX_OUTPUT_POINTS} points")

    for _ in range(rounds):
        refined = [points[0]]
        for left, right in itertools.pairwise(points):
            refined.append(_blend(left, right, 0.75, 0.25, "smooth"))
            refined.append(_blend(left, right, 0.25, 0.75, "smooth"))
        refined.append(points[-1])
        points = refined
    return points


def ellipse(
    cx: float,
    cy: float,
    rx: float,
    ry: float,
    steps: int = 64,
) -> list[Point]:
    """Return a closed ellipse polygon with ``steps`` ordered vertices.

    Vertices start at ``(cx + rx, cy)`` and run clockwise on a y-down canvas. The closing
    edge from the last vertex to the first is implicit.
    """
    center_x = _real(cx, "cx")
    center_y = _real(cy, "cy")
    radius_x = _real(rx, "rx")
    radius_y = _real(ry, "ry")
    if radius_x <= 0.0:
        raise ValueError("rx must be positive")
    if radius_y <= 0.0:
        raise ValueError("ry must be positive")
    count = _count(steps, "steps", 3, MAX_OUTPUT_POINTS)

    points = []
    for index in range(count):
        angle = math.tau * index / count
        x = center_x + radius_x * math.cos(angle)
        y = center_y + radius_y * math.sin(angle)
        points.append(_finite_point(x, y, "ellipse"))
    return points


def transform(
    path: Iterable[Sequence[float]],
    *,
    translate: Sequence[float] = (0, 0),
    scale: Sequence[float] = (1, 1),
    angle: float = 0,
    origin: Sequence[float] = (0, 0),
) -> list[Point]:
    """Transform a path about ``origin``: scale, rotate, then translate.

    Positive degrees turn clockwise on a y-down canvas. Scale factors may be negative or
    zero, and empty paths stay empty.
    """
    points = _path(path)
    tx, ty = _pair(translate, "translate")
    sx, sy = _pair(scale, "scale")
    ox, oy = _pair(origin, "origin")
    degrees = _real(angle, "angle")
    radians = math.radians(math.fmod(degrees, 360.0))
    cos_a = math.cos(radians)
    sin_a = math.sin(radians)

    transformed = []
    for x, y in points:
        local_x = (x - ox) * sx
        local_y = (y - oy) * sy
        rotated_x = local_x * cos_a - local_y * sin_a
        rotated_y = local_x * sin_a + local_y * cos_a
        out_x = rotated_x + ox + tx
        out_y = rotated_y + oy + ty
        transformed.append(_finite_point(out_x, out_y, "transform"))
    return transformed
