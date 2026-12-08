"""Tests for :mod:`mlenz.core.geometry`."""

from __future__ import annotations

import numpy as np
import pytest

from mlenz.core.geometry import PLANES, aspect_scale


def test_square_pixels_need_no_scaling():
    assert aspect_scale(1.0, 1.0) == pytest.approx(1.0)


def test_tall_pixels_are_compressed_horizontally():
    # 1 mm across, 2 mm down: a column is half as wide as a row is tall.
    assert aspect_scale(1.0, 2.0) == pytest.approx(0.5)


def test_wide_pixels_are_stretched_horizontally():
    assert aspect_scale(2.0, 1.0) == pytest.approx(2.0)


def test_anisotropic_slice_thickness_matches_physical_width():
    # 0.5 x 0.5 mm in-plane, 5 mm slice thickness -> coronal/sagittal views.
    assert aspect_scale(0.5, 5.0) == pytest.approx(0.1)


@pytest.mark.parametrize("col,row", [(0.0, 1.0), (1.0, 0.0), (-1.0, 1.0), (1.0, -1.0)])
def test_invalid_spacing_falls_back_to_one(col, row):
    assert aspect_scale(col, row) == pytest.approx(1.0)


# The plane table replaced five branch chains in the window. These tests pin
# the mapping it encodes: (z, y, x) data against an (x, y, z) crosshair.

SHAPE_ZYX = (4, 5, 6)
VOLUME = np.arange(np.prod(SHAPE_ZYX)).reshape(SHAPE_ZYX)


def test_planes_are_indexed_in_ui_order():
    assert [plane.index for plane in PLANES] == [0, 1, 2]


def test_axial_slice_is_a_z_plane():
    assert np.array_equal(PLANES[0].take_slice(VOLUME, 2), VOLUME[2, :, :])


def test_coronal_slice_is_flipped_for_display():
    assert np.array_equal(
        PLANES[1].take_slice(VOLUME, 3), np.flipud(VOLUME[:, 3, :])
    )


def test_sagittal_slice_is_flipped_for_display():
    assert np.array_equal(
        PLANES[2].take_slice(VOLUME, 4), np.flipud(VOLUME[:, :, 4])
    )


def test_pixel_spacing_picks_the_two_axes_of_the_slice():
    spacing = (0.5, 0.6, 3.0)  # x, y, z
    assert PLANES[0].pixel_spacing(spacing) == (0.5, 0.6)
    assert PLANES[1].pixel_spacing(spacing) == (0.5, 3.0)
    assert PLANES[2].pixel_spacing(spacing) == (0.6, 3.0)


def test_display_point_flips_rows_only_where_the_slice_is_flipped():
    crosshair = (1, 2, 3)
    assert PLANES[0].display_point(crosshair, SHAPE_ZYX) == (1, 2)
    assert PLANES[1].display_point(crosshair, SHAPE_ZYX) == (1, SHAPE_ZYX[0] - 1 - 3)
    assert PLANES[2].display_point(crosshair, SHAPE_ZYX) == (2, SHAPE_ZYX[0] - 1 - 3)


@pytest.mark.parametrize("plane", PLANES, ids=lambda p: p.name)
def test_crosshair_update_inverts_display_point(plane):
    crosshair = [1, 2, 3]
    column, row = plane.display_point(tuple(crosshair), SHAPE_ZYX)

    for axis, value in plane.crosshair_update(column, row, SHAPE_ZYX):
        assert value == crosshair[axis]


def test_crosshair_update_clamps_to_the_volume():
    updates = dict(PLANES[0].crosshair_update(-10, 999, SHAPE_ZYX))
    assert updates == {0: 0, 1: SHAPE_ZYX[1] - 1}


@pytest.mark.parametrize("plane", PLANES, ids=lambda p: p.name)
def test_orientation_letters_are_opposite_pairs(plane):
    top, bottom, left, right = plane.orientation
    opposite = {"A": "P", "P": "A", "S": "I", "I": "S", "R": "L", "L": "R"}
    assert opposite[top] == bottom
    assert opposite[left] == right


def test_orientation_letters_follow_the_displayed_axes():
    # Axial: R left, L right, A up, P down. Coronal: S up, I down, R to L.
    # Sagittal: A left, P right, S up, I down.
    assert PLANES[0].orientation == ("A", "P", "R", "L")
    assert PLANES[1].orientation == ("S", "I", "R", "L")
    assert PLANES[2].orientation == ("S", "I", "A", "P")
