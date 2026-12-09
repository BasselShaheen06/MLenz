"""
mlenz.core.loader
~~~~~~~~~~~~~~~~~~~~~
Medical image loading — NIfTI and DICOM series.

All functions are pure: they take a path, return a normalised float32
numpy array of shape (Z, Y, X). No Qt, no matplotlib, no side effects.

Coordinate convention:
    axis 0 = Z (axial slices, inferior → superior)
    axis 1 = Y (coronal slices, anterior → posterior)
    axis 2 = X (sagittal slices, left → right)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import SimpleITK as sitk


@dataclass(frozen=True)
class VolumeData:
    """A loaded volume plus the physical facts needed to interpret it.

    Two axis orders meet in this object, so both are stated explicitly:

    * ``data`` follows numpy convention and is ``(Z, Y, X)``.
    * ``spacing`` follows the image header and is ``(sx, sy, sz)`` — the
      physical size in millimetres of one voxel along X, Y and Z.

    Use :attr:`spacing_zyx` whenever multiplying against ``data.shape``;
    doing it by hand is how organ volumes end up silently wrong.
    """

    data: np.ndarray
    spacing: tuple[float, float, float]  # (sx, sy, sz)
    raw_min: float
    raw_max: float
    modality: str | None = None
    orientation: str | None = None
    meta: dict[str, str] = field(default_factory=dict)
    rescale_applied: bool = False

    @property
    def spacing_zyx(self) -> tuple[float, float, float]:
        """Voxel spacing in the same axis order as ``data``: ``(sz, sy, sx)``."""
        sx, sy, sz = self.spacing
        return sz, sy, sx

    @property
    def physical_extent(self) -> tuple[float, float, float]:
        """Volume size in millimetres as ``(extent_z, extent_y, extent_x)``."""
        return tuple(dim * step for dim, step in zip(self.data.shape, self.spacing_zyx))


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def load_nifti(path: str | Path) -> VolumeData:
    """
    Load a NIfTI file (.nii or .nii.gz).

    Args:
        path: Path to the NIfTI file.

    Returns:
        float32 array of shape (Z, Y, X), values normalised to [0, 1].

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the file cannot be read as a medical image.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    try:
        image = sitk.ReadImage(str(path))
        # Capture DICOM metadata first: DICOMOrientImageFilter drops every
        # metadata key, so reading tags after reorientation returns nothing.
        meta = _get_meta(image)
        image = _apply_slice_spacing(image, meta)
        image, orientation = _orient_image(image)
    except Exception as exc:
        raise ValueError(f"Could not read NIfTI file: {path}\n{exc}") from exc

    return _volume_from(image, meta, orientation)


def load_dicom_series(directory: str | Path) -> VolumeData:
    """
    Load a DICOM series from a directory.

    SimpleITK automatically sorts slices by position using DICOM metadata,
    which is more reliable than sorting by filename.

    Args:
        directory: Path to the folder containing .dcm files.

    Returns:
        float32 array of shape (Z, Y, X), values normalised to [0, 1].

    Raises:
        FileNotFoundError: If the directory does not exist.
        ValueError: If no DICOM series is found or the series cannot be read.
    """
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"Directory not found: {directory}")

    reader = sitk.ImageSeriesReader()
    series_ids = reader.GetGDCMSeriesIDs(str(directory))
    if not series_ids:
        raise ValueError(f"No DICOM series found in: {directory}")

    # Use the first series found
    file_names = reader.GetGDCMSeriesFileNames(str(directory), series_ids[0])
    reader.SetFileNames(file_names)
    # The assembled volume carries no metadata at all; per-slice tags are only
    # collected when this is enabled, and without them modality and rescale
    # tags are lost.
    reader.MetaDataDictionaryArrayUpdateOn()

    try:
        image = reader.Execute()
        meta = _series_meta(reader)
        image = _apply_slice_spacing(image, meta)
        image, orientation = _orient_image(image)
    except Exception as exc:
        raise ValueError(
            f"Could not read DICOM series in: {directory}\n{exc}"
        ) from exc

    return _volume_from(image, meta, orientation)


def load_single_dicom(path: str | Path) -> VolumeData:
    """
    Load a single DICOM file.

    For single-file DICOM (2D slice), returns a (1, H, W) array so the
    rest of the application can treat it as a 3D volume of depth 1.

    Args:
        path: Path to the .dcm file.

    Returns:
        float32 array of shape (1, H, W) or (Z, Y, X), normalised to [0, 1].
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

    try:
        image = sitk.ReadImage(str(path))
        meta = _get_meta(image)
        image = _apply_slice_spacing(image, meta)
        image, orientation = _orient_image(image)
    except Exception as exc:
        raise ValueError(
            f"Could not read DICOM file: {path}\n{exc}"
        ) from exc

    return _volume_from(image, meta, orientation)


def guess_loader(path: str | Path) -> VolumeData:
    """
    Detect file type and call the appropriate loader.

    Handles:
        .nii, .nii.gz  → load_nifti
        .dcm            → load_single_dicom
        directory       → load_dicom_series

    Args:
        path: Path to file or directory.

    Returns:
        float32 numpy array of shape (Z, Y, X), normalised to [0, 1].
    """
    path = Path(path)
    if path.is_dir():
        return load_dicom_series(path)
    suffix = "".join(path.suffixes).lower()
    if suffix in (".nii", ".nii.gz"):
        return load_nifti(path)
    if suffix == ".dcm":
        return load_single_dicom(path)
    # Fall back to SimpleITK and let it decide
    try:
        image = sitk.ReadImage(str(path))
        meta = _get_meta(image)
        image = _apply_slice_spacing(image, meta)
        image, orientation = _orient_image(image)
    except Exception as exc:
        raise ValueError(
            f"Unsupported file format or unreadable file: {path}\n{exc}"
        ) from exc

    return _volume_from(image, meta, orientation)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def volume_from_array(
    array: np.ndarray,
    spacing: tuple[float, float, float],
    *,
    modality: str | None = None,
    meta: dict[str, str] | None = None,
    orientation: str | None = None,
    rescale_applied: bool = False,
) -> VolumeData:
    """Package an in-memory array the same way a loaded file is packaged.

    The viewer works on data normalised to [0, 1] and keeps the raw range so
    that Hounsfield-unit presets can be mapped back. Anything that builds a
    volume without touching a file — the synthetic sample, tests — must go
    through here or it will hand the renderer raw units by mistake.
    """
    if array.ndim == 2:
        array = array[np.newaxis, ...]             # (H, W) → (1, H, W)
    if array.ndim != 3:
        raise ValueError(
            f"Expected a 3-D volume, got {array.ndim} dimensions {array.shape}. "
            "MLenz reads one spatial volume; split time series and multi-channel "
            "stacks before opening them."
        )

    norm, lo, hi = _normalise(array)
    return VolumeData(
        norm,
        spacing,
        lo,
        hi,
        modality=modality,
        meta=meta or {},
        rescale_applied=rescale_applied,
        orientation=orientation,
    )


def _volume_from(
    image: sitk.Image, meta: dict[str, str], orientation: str
) -> VolumeData:
    """Normalise an image and package it with the header it came from.

    Every loader ends here. Keeping the construction in one place is what
    stops a new path from quietly forgetting ``rescale_applied`` or the
    modality — both of which change how the volume is displayed.

    Colour and vector pixels are collapsed to one value per voxel here:
    a palette-colour ultrasound otherwise arrives as ``(Z, Y, X, 3)`` and
    the viewer, which indexes three axes, fails on unpacking.
    """
    array = sitk.GetArrayFromImage(image)
    components = image.GetNumberOfComponentsPerPixel()
    if components > 1:
        array = _to_grayscale(array, components)
    if array.ndim != 3:
        raise ValueError(
            f"Expected a 3-D volume, got {array.ndim} dimensions {array.shape}. "
            "MLenz reads one spatial volume; split time series and multi-channel "
            "stacks before opening them."
        )
    return volume_from_array(
        array,                                         # (Z, Y, X)
        _get_spacing(image),
        modality=meta.get("0008|0060"),
        meta=meta,
        orientation=orientation,
        rescale_applied=_has_rescale(meta),
    )


def _to_grayscale(array: np.ndarray, components: int) -> np.ndarray:
    """Collapse a trailing colour/vector axis to a single value per voxel.

    Three- and four-channel images (RGB, RGBA) use the standard luminance
    weights, which preserve the contrast radiologists expect. Other vector
    images are reduced by magnitude, the usual scalar summary of a vector
    field.
    """
    if components in (3, 4):
        rgb = array[..., :3].astype(np.float32)
        weights = np.array([0.299, 0.587, 0.114], dtype=np.float32)
        return rgb @ weights
    return np.sqrt(np.sum(array.astype(np.float32) ** 2, axis=-1))


def _normalise(array: np.ndarray) -> tuple[np.ndarray, float, float]:
    """
    Convert any numeric array to float32 normalised to [0, 1].

    Handles edge case where min == max (uniform volume) by returning zeros.
    """
    array = array.astype(np.float32)
    lo, hi = float(array.min()), float(array.max())
    if hi > lo:
        return (array - lo) / (hi - lo), lo, hi
    return np.zeros_like(array, dtype=np.float32), lo, hi


def _get_spacing(image: sitk.Image) -> tuple[float, float, float]:
    sx, sy, sz = image.GetSpacing()
    return float(sx), float(sy), float(sz)


def _get_meta(image: sitk.Image) -> dict[str, str]:
    """Return every metadata key on the image, as a plain dict.

    Must be called *before* reorientation: ``DICOMOrientImageFilter`` drops
    all metadata, so tags read afterwards come back empty.
    """
    try:
        return {key: image.GetMetaData(key) for key in image.GetMetaDataKeys()}
    except RuntimeError:
        return {}


def _has_rescale(meta: dict[str, str]) -> bool:
    """True when the DICOM headers carry rescale tags.

    SimpleITK applies ``RescaleSlope``/``RescaleIntercept`` while reading, so
    when these tags are present the voxel values are already in modality units
    (Hounsfield units for CT). Applying them a second time would be wrong.
    """
    return "0028|1053" in meta or "0028|1052" in meta


def _apply_slice_spacing(image: sitk.Image, meta: dict[str, str]) -> sitk.Image:
    """Fill in through-plane spacing when the reader leaves it at 1.0 mm.

    GDCM reports 1.0 mm between frames of a multi-frame DICOM even when
    ``SpacingBetweenSlices`` or ``SliceThickness`` says otherwise, which
    squashes coronal and sagittal reconstructions. The value is set *before*
    reorientation so the orienter permutes it along with the axes.
    """
    if image.GetDimension() != 3:
        return image  # a 4-D series is rejected later, with a readable message
    if image.GetSize()[2] <= 1:
        return image

    sx, sy, sz = image.GetSpacing()
    if abs(sz - 1.0) > 1e-6:
        return image  # the reader already knew the real spacing

    for key in ("0018|0088", "0028|0018"):  # SpacingBetweenSlices, SliceThickness
        value = _meta_float(meta, key)
        if value is not None and value > 0:
            image.SetSpacing((sx, sy, float(value)))
            return image
    return image


def _series_meta(
    reader: sitk.ImageSeriesReader, slice_index: int = 0
) -> dict[str, str]:
    """Collect the tags of one slice of a series.

    ``ImageSeriesReader`` keeps metadata per slice, not on the volume, and only
    after ``MetaDataDictionaryArrayUpdateOn()``. Slice 0 is representative for
    the series — modality, rescale and patient tags do not change between
    slices.
    """
    try:
        return {
            key: reader.GetMetaData(slice_index, key)
            for key in reader.GetMetaDataKeys(slice_index)
        }
    except RuntimeError:
        # A series with no readable slices: SimpleITK reports this as a
        # runtime error, and an empty dict is the honest answer.
        return {}


def _meta_float(meta: dict[str, str], key: str) -> float | None:
    raw = meta.get(key)
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _orient_image(image: sitk.Image, desired: str = "LPS") -> tuple[sitk.Image, str]:
    """Reorient image to a standard coordinate system using SimpleITK."""
    try:
        orienter = sitk.DICOMOrientImageFilter()
        orienter.SetDesiredCoordinateOrientation(desired)
        oriented = orienter.Execute(image)
        return oriented, desired
    except RuntimeError:
        # No orientation information (plain NIfTI, unusual DICOM): keep the
        # axes as the reader produced them.
        return image, "native"
