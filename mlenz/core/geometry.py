"""Pure geometry helpers shared by the viewer.

No Qt, no file I/O — safe to import in tests and scripts.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Plane:
    """One anatomical plane and how it maps onto a ``(z, y, x)`` volume.

    Two coordinate systems meet here. ``data`` is indexed ``(z, y, x)``, while
    the crosshair and the spacing tuple are ``(x, y, z)``. The table below is
    the only place that relationship is written down, so the viewer does not
    repeat it in a branch per plane.

    Attributes:
        index: Plane number used throughout the UI (0 axial, 1 coronal,
            2 sagittal).
        name: Label shown in the viewport title.
        slice_axis: Axis of ``data`` that the slice slider walks.
        crosshair_axis: Component of ``(x, y, z)`` that the slider sets.
        col: Component of ``(x, y, z)`` shown left to right.
        row: Component of ``(x, y, z)`` shown top to bottom.
        flip_rows: Whether ``row`` increases upward in the image, which is
            how coronal and sagittal slices are conventionally drawn.
        orientation: Anatomical letters at the ``(top, bottom, left, right)``
            edges of the slice, assuming an LPS volume.
    """

    index: int
    name: str
    slice_axis: int
    crosshair_axis: int
    col: int
    row: int
    flip_rows: bool
    orientation: tuple[str, str, str, str]

    def take_slice(self, data: np.ndarray, index: int) -> np.ndarray:
        """Return the 2-D slice at ``index``, oriented for display."""
        plane = np.take(data, index, axis=self.slice_axis)
        return np.flipud(plane) if self.flip_rows else plane

    def pixel_spacing(
        self, spacing_xyz: tuple[float, float, float]
    ) -> tuple[float, float]:
        """Physical pixel size of this slice as ``(column, row)``."""
        return spacing_xyz[self.col], spacing_xyz[self.row]

    def display_point(
        self, crosshair: tuple[int, int, int], data_shape: tuple[int, ...]
    ) -> tuple[int, int]:
        """Where ``crosshair`` falls in this plane's 2-D image.

        Args:
            crosshair: Position as ``(x, y, z)`` voxel indices.
            data_shape: Shape of the volume as ``(z, y, x)``.
        """
        size_xyz = (data_shape[2], data_shape[1], data_shape[0])
        column = crosshair[self.col]
        row = crosshair[self.row]
        if self.flip_rows:
            row = size_xyz[self.row] - 1 - row
        return column, row

    def crosshair_update(
        self, column: float, row: float, data_shape: tuple[int, ...]
    ) -> tuple[tuple[int, int], tuple[int, int]]:
        """Inverse of :meth:`display_point` for a click at ``(column, row)``.

        Returns two ``(component, value)`` pairs for the crosshair, already
        clamped to the volume.
        """
        size_xyz = (data_shape[2], data_shape[1], data_shape[0])

        column_value = int(np.clip(column, 0, size_xyz[self.col] - 1))
        row_value = row
        if self.flip_rows:
            row_value = size_xyz[self.row] - 1 - row
        row_value = int(np.clip(row_value, 0, size_xyz[self.row] - 1))
        return (self.col, column_value), (self.row, row_value)


#: The three planes, in UI index order.
PLANES: tuple[Plane, ...] = (
    Plane(
        index=0,
        name="Axial",
        slice_axis=0,
        crosshair_axis=2,
        col=0,
        row=1,
        flip_rows=False,
        orientation=("A", "P", "R", "L"),
    ),
    Plane(
        index=1,
        name="Coronal",
        slice_axis=1,
        crosshair_axis=1,
        col=0,
        row=2,
        flip_rows=True,
        orientation=("S", "I", "R", "L"),
    ),
    Plane(
        index=2,
        name="Sagittal",
        slice_axis=2,
        crosshair_axis=0,
        col=1,
        row=2,
        flip_rows=True,
        orientation=("S", "I", "A", "P"),
    ),
)


def aspect_scale(col_spacing: float, row_spacing: float) -> float:
    """Horizontal scale that gives pixels their true physical proportions.

    A slice is a grid of pixels whose physical width (``col_spacing``) and
    height (``row_spacing``) usually differ — for example 0.5 x 0.5 mm
    in-plane but 5 mm between slices. Displaying such a slice with square
    pixels distorts anatomy, so the horizontal axis is scaled by the ratio
    of column spacing to row spacing.

    Args:
        col_spacing: Physical width of one pixel, in millimetres.
        row_spacing: Physical height of one pixel, in millimetres.

    Returns:
        Multiplier for the horizontal axis. ``1.0`` when pixels are already
        square or when the spacing is invalid.
    """
    if col_spacing <= 0 or row_spacing <= 0:
        return 1.0
    return col_spacing / row_spacing
