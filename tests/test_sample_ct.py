"""The shipped sample has to be valid enough for strict DICOM readers.

GDCM — the reader behind the browser build — refuses an instance whose file
meta has no ``(0002,0000)`` group length. SimpleITK does not, so a file can
read perfectly on the desktop and fail in the browser. That regression is what
these tests pin down.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pydicom")

import pydicom  # noqa: E402

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "sample_ct_head.dcm"


def test_file_meta_starts_with_its_group_length() -> None:
    raw = SAMPLE.read_bytes()
    assert raw[128:132] == b"DICM"
    # (0002,0000) UL 4, then the value: the first element after the preamble.
    assert raw[132:136] == b"\x02\x00\x00\x00"
    assert raw[136:138] == b"UL"


def test_sample_carries_the_identifiers_a_series_needs() -> None:
    ds = pydicom.dcmread(SAMPLE)
    assert ds.StudyInstanceUID
    assert ds.SeriesInstanceUID
    assert ds.FrameOfReferenceUID
    assert int(ds.NumberOfFrames) == 48
    assert float(ds.RescaleIntercept) == -1024.0
    assert int(ds.Rows) == 128 and int(ds.Columns) == 128


def test_generator_writes_the_group_length(tmp_path: Path) -> None:
    from tools.make_sample_ct import write_sample_ct

    path = write_sample_ct(tmp_path / "head.dcm", size=32, slices=4)
    raw = path.read_bytes()
    assert raw[128:132] == b"DICM"
    assert raw[132:136] == b"\x02\x00\x00\x00"


def test_generated_series_uses_one_uid_per_slice(tmp_path: Path) -> None:
    from tools.make_sample_ct import write_sample_ct_series

    directory = write_sample_ct_series(tmp_path / "series", size=32, slices=4)
    instances = [pydicom.dcmread(path) for path in sorted(directory.iterdir())]
    assert len(instances) == 4
    assert len({ds.SOPInstanceUID for ds in instances}) == 4
    assert len({ds.SeriesInstanceUID for ds in instances}) == 1
