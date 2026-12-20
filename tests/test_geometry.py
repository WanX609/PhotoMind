"""Tests for the standalone geometry helpers."""

import math

import pytest
from impasto.geometry import cubic, ellipse, resample, smooth, transform


def assert_points_close(actual, expected, tolerance=1e-9):
    assert len(actual) == len(expected)
    for (actual_x, actual_y), (expected_x, expected_y) in zip(actual, expected):
        assert actual_x == pytest.approx(expected_x, abs=tolerance)
        assert actual_y == pytest.approx(expected_y, abs=tolerance)


def test_cubic_includes_endpoints_and_returns_steps_plus_one_points():
    points = cubic((0, 0), (0, 1), (1, 1), (1, 0))
    assert len(points) == 33
    assert points[0] == (0.0, 0.0)
    assert points[-1] == (1.0, 0.0)
    assert all(isinstance(value, float) for point in points for value in point)
    assert all(math.isfinite(value) for point in points for value in point)


def test_cubic_known_collinear_samples_and_single_step():
    points = cubic((0, 0), (1, 3), (2, 6), (3, 9), steps=3)
    assert_points_close(points, [(0, 0), (1, 3), (2, 6), (3, 9)])
    assert cubic((0, 0), (1, 3), (2, 6), (3, 9), steps=1) == [
        (0.0, 0.0),
        (3.0, 9.0),
    ]


def test_cubic_symmetric_curve_is_symmetric():
    points = cubic((-1, 0), (-1, 2), (1, 2), (1, 0), steps=8)
    mirrored = [(-x, y) for x, y in reversed(points)]
    assert_points_close(points, mirrored)


def test_cubic_rejects_invalid_controls_and_steps():
    with pytest.raises(ValueError):
        cubic((math.nan, 0), (0, 1), (1, 1), (1, 0))
    with pytest.raises(ValueError):
        cubic((0, 0), (0, math.inf), (1, 1), (1, 0))
    with pytest.raises(TypeError):
        cubic((0, 0), (0, 1), (1, 1), (True, 0))
    with pytest.raises(ValueError):
        cubic((0, 0), (0, 1), (1, 1, 2), (1, 0))
    with pytest.raises(ValueError):
        cubic((0, 0), (0, 1), (1, 1), (1, 0), steps=0)
    with pytest.raises(TypeError):
        cubic((0, 0), (0, 1), (1, 1), (1, 0), steps=2.5)
    with pytest.raises(ValueError):
        cubic((0, 0), (0, 1), (1, 1), (1, 0), steps=10**9)


def test_resample_straight_line_keeps_endpoints_and_requested_spacing():
    points = resample([(0, 0), (10, 0)], 2.5)
    assert points[0] == (0.0, 0.0)
    assert points[-1] == (10.0, 0.0)
    assert_points_close(
        points,
        [(0, 0), (2.5, 0), (5, 0), (7.5, 0), (10, 0)],
    )


def test_resample_polyline_uses_equal_arc_length_including_turns():
    points = resample([(0, 0), (1, 0), (1, 1)], 0.4)
    assert_points_close(
        points,
        [(0, 0), (0.4, 0), (0.8, 0), (1, 0.2), (1, 0.6), (1, 1)],
    )
    chords = [math.dist(points[index], points[index + 1]) for index in range(len(points) - 1)]
    assert chords == pytest.approx([0.4, 0.4, math.hypot(0.2, 0.2), 0.4, 0.4])


@pytest.mark.parametrize("spacing", [0.6, 0.7, 0.9])
def test_resample_non_divisible_spacing_uses_equal_gaps_within_budget(spacing):
    points = resample([(0, 0), (2, 0)], spacing)
    expected_segments = math.ceil(2 / spacing)
    assert len(points) == expected_segments + 1
    gaps = [math.dist(points[index], points[index + 1]) for index in range(len(points) - 1)]
    assert gaps == pytest.approx([gaps[0]] * len(gaps))
    assert all(0 < gap <= spacing + 1e-12 for gap in gaps)
    assert points[0] == (0.0, 0.0)
    assert points[-1] == (2.0, 0.0)


def test_resample_handles_sparse_degenerate_and_duplicate_vertices():
    assert resample([(0, 0), (1, 1)], 5) == [(0.0, 0.0), (1.0, 1.0)]
    assert resample([(2, 3)], 0.5) == [(2.0, 3.0)]
    assert resample([], 0.5) == []
    assert resample([(2, 3), (2, 3), (2, 3)], 0.5) == [(2.0, 3.0)]
    points = resample([(0, 0), (0, 0), (2, 0), (2, 0), (4, 0)], 1.0)
    assert_points_close(points, [(0, 0), (1, 0), (2, 0), (3, 0), (4, 0)])


@pytest.mark.parametrize("spacing", [0, -0.5, math.nan, math.inf, -math.inf])
def test_resample_rejects_non_positive_or_non_finite_spacing(spacing):
    with pytest.raises(ValueError):
        resample([(0, 0), (1, 0)], spacing)


def test_resample_rejects_excessive_output_and_bad_coordinates():
    with pytest.raises(ValueError, match="exceed"):
        resample([(0, 0), (1, 0)], 1e-12)
    with pytest.raises(ValueError):
        resample([(0, 0), (math.nan, 1)], 1.0)
    with pytest.raises(TypeError):
        resample([(0, 0), ("1", 2)], 1.0)


def test_smooth_chaikin_cuts_corners_and_preserves_endpoints():
    path = [(0, 0), (1, 0), (1, 1)]
    points = smooth(path)
    assert points[0] == (0.0, 0.0)
    assert points[-1] == (1.0, 1.0)
    assert_points_close(
        points,
        [(0, 0), (0.25, 0), (0.75, 0), (1, 0.25), (1, 0.75), (1, 1)],
    )


def test_smooth_iterations_expand_points_and_stay_inside_bounds():
    path = [(0, 0), (2, 0), (2, 2), (0, 2)]
    once = smooth(path)
    twice = smooth(path, iterations=2)
    assert len(once) == 8
    assert len(twice) == 16
    assert once[0] == twice[0] == (0.0, 0.0)
    assert once[-1] == twice[-1] == (0.0, 2.0)
    assert all(0 <= x <= 2 and 0 <= y <= 2 for x, y in twice)


def test_smooth_zero_iterations_and_short_paths_return_copies():
    path = [(0, 0), (2, 0)]
    zero = smooth(path, iterations=0)
    assert zero == [(0.0, 0.0), (2.0, 0.0)]
    assert zero is not path
    assert smooth(path, iterations=4) == [(0.0, 0.0), (2.0, 0.0)]
    assert smooth([], iterations=3) == []
    assert smooth([(1, 2)], iterations=3) == [(1.0, 2.0)]


def test_smooth_rejects_invalid_iterations_and_excessive_expansion():
    with pytest.raises(ValueError):
        smooth([(0, 0), (1, 0), (2, 0)], iterations=-1)
    with pytest.raises(TypeError):
        smooth([(0, 0), (1, 0), (2, 0)], iterations=1.5)
    with pytest.raises(TypeError):
        smooth([(0, 0), (1, 0), (2, 0)], iterations=True)
    with pytest.raises(ValueError):
        smooth([(0, 0), (1, 0), (2, 0)], iterations=16)
    with pytest.raises(ValueError):
        smooth([(0, 0), (1, 0), (2, 0)], iterations=10**9)


def test_ellipse_returns_ordered_closed_polygon_without_repeated_vertex():
    center_x, center_y, radius_x, radius_y = 1.0, 2.0, 3.0, 2.0
    points = ellipse(center_x, center_y, radius_x, radius_y, steps=8)
    assert len(points) == 8
    assert points[0] == pytest.approx((center_x + radius_x, center_y))
    assert points[-1] != points[0]
    for x, y in points:
        normalized = ((x - center_x) / radius_x) ** 2 + ((y - center_y) / radius_y) ** 2
        assert normalized == pytest.approx(1.0)
    angles = [
        math.atan2((y - center_y) / radius_y, (x - center_x) / radius_x) % math.tau
        for x, y in points
    ]
    assert angles == sorted(angles)
    assert len(ellipse(0, 0, 1, 1)) == 64


def test_ellipse_four_steps_hits_axes_in_counterclockwise_order():
    points = ellipse(0, 0, 2, 1, steps=4)
    assert_points_close(points, [(2, 0), (0, 1), (-2, 0), (0, -1)], 1e-12)


def test_ellipse_rejects_invalid_radii_centers_and_steps():
    with pytest.raises(ValueError):
        ellipse(0, 0, 0, 1)
    with pytest.raises(ValueError):
        ellipse(0, 0, 1, -1)
    with pytest.raises(ValueError):
        ellipse(math.nan, 0, 1, 1)
    with pytest.raises(ValueError):
        ellipse(0, math.inf, 1, 1)
    with pytest.raises(ValueError):
        ellipse(0, 0, 1, 1, steps=2)
    with pytest.raises(TypeError):
        ellipse(0, 0, 1, 1, steps=4.0)
    with pytest.raises(ValueError):
        ellipse(0, 0, 1, 1, steps=10**9)


def test_transform_applies_scale_rotation_origin_and_translation_in_order():
    points = transform(
        [(2, 3)],
        translate=(5, -1),
        scale=(2, 3),
        angle=90,
        origin=(1, 1),
    )
    assert_points_close(points, [(0, 2)])


def test_transform_defaults_and_angle_in_degrees():
    path = [(1, 2), (3, 4)]
    identity = transform(path)
    assert identity == [(1.0, 2.0), (3.0, 4.0)]
    assert identity is not path
    rotated = transform([(1, 0)], angle=90)
    assert_points_close(rotated, [(0, 1)])


def test_transform_supports_negative_and_zero_scale():
    reflected = transform([(3, 4)], scale=(-1, 2), origin=(1, 1))
    assert_points_close(reflected, [(-1, 7)])
    collapsed = transform(
        [(2, 3), (4, 5)],
        scale=(0, 0),
        translate=(2, -1),
        origin=(1, 1),
    )
    assert_points_close(collapsed, [(3, 0), (3, 0)])


def test_transform_empty_path_and_invalid_parameters():
    assert transform([]) == []
    with pytest.raises(ValueError):
        transform([(0, 0)], angle=math.inf)
    with pytest.raises(ValueError):
        transform([(0, 0)], scale=(math.nan, 1))
    with pytest.raises(ValueError):
        transform([(0, 0)], translate=(1,))
    with pytest.raises(TypeError):
        transform([(0, 0)], origin=(0, True))
    with pytest.raises(ValueError):
        transform([(math.inf, 0)])
    with pytest.raises(ValueError, match="non-finite"):
        transform([(1e308, 0)], scale=(10, 1))


def test_functions_do_not_mutate_input_paths():
    path = [(0, 0), (2, 0), (2, 2)]
    original = list(path)
    resample(path, 0.5)
    smooth(path, iterations=2)
    transform(path, angle=30)
    assert path == original
