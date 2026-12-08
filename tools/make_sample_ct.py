"""Generate a synthetic head CT for trying the viewer.

MLenz ships no patient data. This writes a phantom whose voxels are already in
Hounsfield units (``RescaleSlope`` 1, ``RescaleIntercept`` -1024), so it
exercises the CT path end to end: rescale tags, HU conversion and the window
presets.

Two layouts are available:

* a **multi-frame DICOM** â€” one file, read as a 3-D volume (the default);
* a **series folder** â€” one file per slice, which is how scanners normally
  write CT, and what the *Load Series* button expects.

Usage::

    python tools/make_sample_ct.py
    python tools/make_sample_ct.py --series
    python tools/make_sample_ct.py --out samples/head.dcm --slices 64
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
from pydicom.dataset import FileDataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian

# Allow `python tools/make_sample_ct.py` from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mlenz.core.phantom import head_ct  # noqa: E402

CT_IMAGE_STORAGE = "1.2.840.10008.5.1.4.1.1.2"

# Fixed identifiers make the sample reproducible: regenerating it produces the
# same bytes instead of a new UID every run. These are in the standard's
# private example range, not real institutions.
STUDY_UID = "1.2.826.0.1.3680043.10.999.1"
SERIES_UID = "1.2.826.0.1.3680043.10.999.2"
FRAME_UID = "1.2.826.0.1.3680043.10.999.3"
INSTANCE_UID = "1.2.826.0.1.3680043.10.999.4"


def _base_dataset(path: Path, rows: int, columns: int) -> FileDataset:
    """Create a CT dataset with the attributes every slice shares."""
    file_meta = FileMetaDataset()
    file_meta.MediaStorageSOPClassUID = CT_IMAGE_STORAGE
    file_meta.MediaStorageSOPInstanceUID = INSTANCE_UID
    file_meta.TransferSyntaxUID = ExplicitVRLittleEndian

    ds = FileDataset(str(path), {}, file_meta=file_meta, preamble=b"\0" * 128)
    ds.SOPClassUID = file_meta.MediaStorageSOPClassUID
    ds.SOPInstanceUID = file_meta.MediaStorageSOPInstanceUID

    # A DICOM instance without these three UIDs is not a valid instance, and
    # some readers (GDCM in the browser, notably) refuse to open it at all.
    ds.StudyInstanceUID = STUDY_UID
    ds.SeriesInstanceUID = SERIES_UID
    ds.FrameOfReferenceUID = FRAME_UID
    ds.InstanceNumber = 1
    ds.ImageType = ["ORIGINAL", "PRIMARY", "AXIAL"]

    ds.PatientName = "Synthetic^Phantom"
    ds.PatientID = "PHANTOM"
    ds.StudyDescription = "MLenz synthetic head CT"
    ds.SeriesDescription = "Synthetic head CT"
    ds.Modality = "CT"

    ds.Rows, ds.Columns = rows, columns
    ds.SamplesPerPixel = 1
    ds.PhotometricInterpretation = "MONOCHROME2"
    ds.BitsAllocated = 16
    ds.BitsStored = 16
    ds.HighBit = 15
    ds.PixelRepresentation = 0

    ds.RescaleSlope = 1.0
    ds.RescaleIntercept = -1024.0
    ds.WindowCenter = 40
    ds.WindowWidth = 80
    ds.ImageOrientationPatient = [1.0, 0.0, 0.0, 0.0, 1.0, 0.0]
    return ds


def _stored_pixels(hu: np.ndarray) -> bytes:
    """DICOM stores unsigned integers; the intercept puts them back in HU."""
    stored = np.clip(np.round(hu) + 1024.0, 0, 4095).astype(np.uint16)
    return stored.tobytes()


def write_sample_ct(
    path: str | Path,
    size: int = 128,
    slices: int = 48,
    spacing: float = 1.5,
    slice_thickness: float = 3.0,
    seed: int = 0,
) -> Path:
    """Write the phantom as one multi-frame DICOM and return its path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)

    hu = head_ct(
        size=size,
        slices=slices,
        spacing=spacing,
        slice_thickness=slice_thickness,
        seed=seed,
    )

    ds = _base_dataset(path, size, size)
    ds.NumberOfFrames = slices
    ds.PixelSpacing = [spacing, spacing]
    ds.SliceThickness = slice_thickness
    ds.SpacingBetweenSlices = slice_thickness
    ds.ImagePositionPatient = [0.0, 0.0, 0.0]
    ds.SliceLocation = 0.0
    ds.PixelData = _stored_pixels(hu)
    ds.save_as(str(path), enforce_file_format=True)
    return path


def write_sample_ct_series(
    directory: str | Path,
    size: int = 128,
    slices: int = 48,
    spacing: float = 1.5,
    slice_thickness: float = 3.0,
    seed: int = 0,
) -> Path:
    """Write the phantom as a folder of single-slice DICOM files."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    hu = head_ct(
        size=size,
        slices=slices,
        spacing=spacing,
        slice_thickness=slice_thickness,
        seed=seed,
    )
    for index in range(slices):
        path = directory / f"slice_{index:03d}.dcm"
        ds = _base_dataset(path, size, size)
        # One instance per slice: readers group by SeriesInstanceUID and need a
        # distinct SOPInstanceUID to keep the slices apart.
        instance_uid = f"{INSTANCE_UID}.{index + 1}"
        ds.file_meta.MediaStorageSOPInstanceUID = instance_uid
        ds.SOPInstanceUID = instance_uid
        ds.InstanceNumber = index + 1
        ds.PixelSpacing = [spacing, spacing]
        ds.SliceThickness = slice_thickness
        ds.SpacingBetweenSlices = slice_thickness
        # SimpleITK sorts the series by this tag, not by filename.
        ds.ImagePositionPatient = [0.0, 0.0, float(index) * slice_thickness]
        ds.SliceLocation = float(index) * slice_thickness
        ds.PixelData = _stored_pixels(hu[index])
        ds.save_as(str(path), enforce_file_format=True)

    return directory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--out",
        default="samples/sample_ct_head.dcm",
        help="output file, or output folder with --series",
    )
    parser.add_argument("--size", type=int, default=128, help="in-plane voxels")
    parser.add_argument("--slices", type=int, default=48, help="axial slices")
    parser.add_argument("--spacing", type=float, default=1.5, help="mm per pixel")
    parser.add_argument(
        "--slice-thickness", type=float, default=3.0, help="mm between slices"
    )
    parser.add_argument(
        "--series",
        action="store_true",
        help="write a folder of slices instead of one multi-frame file",
    )
    args = parser.parse_args(argv)

    if args.series:
        out = args.out
        if out.endswith(".dcm"):
            out = str(Path(out).with_suffix(""))
        path = write_sample_ct_series(
            out,
            size=args.size,
            slices=args.slices,
            spacing=args.spacing,
            slice_thickness=args.slice_thickness,
        )
        print(f"wrote {args.slices} slices to {path}")
        print("Open the folder in MLenz with Load Series.")
    else:
        path = write_sample_ct(
            args.out,
            size=args.size,
            slices=args.slices,
            spacing=args.spacing,
            slice_thickness=args.slice_thickness,
        )
        megabytes = path.stat().st_size / 1_048_576
        print(f"wrote {path}  ({megabytes:.1f} MB)")
        print("Open it in MLenz with Load DICOM.")
    print("Then pick a preset (Brain, Bone, Lung) under any plane.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

