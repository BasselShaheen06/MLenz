# Installation

## Requirements

- Python 3.10 or later
- A GPU with OpenGL support (for the 3D volume rendering)
- Windows, macOS, or Linux

## Step 1 — Clone

```bash
git clone https://github.com/BasselShaheen06/MLenz.git
cd MLenz
```

## Step 2 — Virtual environment

Windows:

```powershell
python -m venv venv
venv\Scripts\activate
```

macOS / Linux:

```bash
python -m venv venv
source venv/bin/activate
```

## Step 3 — Install

For normal use:

```bash
pip install .
```

That installs the dependencies and a `mlenz` command. For development, install
the test and lint tools as well:

```bash
pip install -e ".[dev]"
```

If you prefer to work from `requirements.txt`:

```bash
pip install -r requirements.txt
pip install -e .
```

| Package | Purpose |
|---|---|
| `PySide6` | GUI framework (LGPL, so the project can stay MIT) |
| `pyqtgraph` | Slice canvas — zoom, pan, draggable crosshairs |
| `SimpleITK` | NIfTI and DICOM reading, orientation, spacing |
| `vtk` | GPU volume rendering |
| `numpy` | Array operations |
| `matplotlib` | Colormaps used through pyqtgraph |

Development only:

| Package | Purpose |
|---|---|
| `pytest` | Test suite |
| `ruff` | Linting and import order |
| `pydicom` | Writes the synthetic DICOM used in tests |
| `nibabel` | Reads NIfTI files in tests |

## Step 4 — Run

```bash
python main.py
```

or, after `pip install .`:

```bash
mlenz
```

---

## Test data

No patient data ships with the repository. Two samples are available:

| Path | What it is |
|---|---|
| `Dataset/sub-0003_T1w.nii.gz` | A real brain MRI in NIfTI format |
| `samples/sample_ct_head.dcm` | A synthetic head CT, already in Hounsfield units |

Open the first with **Load NIfTI** and the second with **Load DICOM**. The
synthetic CT exercises the whole CT path — rescale tags, HU conversion and the
Brain / Bone / Lung presets.

You can regenerate it, or write the same phantom as a folder of slices:

```bash
python tools/make_sample_ct.py
python tools/make_sample_ct.py --series --out samples/series
```

The second form is what **Load Series** expects, and it matches how a scanner
writes CT.

## Real datasets

| Source | URL | Format | Registration |
|---|---|---|---|
| Medical Segmentation Decathlon | medicaldecathlon.com | NIfTI | No |
| IXI Dataset | brain-development.org/ixi-dataset | NIfTI | No |
| OpenNeuro | openneuro.org | NIfTI | No |
| TCIA | cancerimagingarchive.net | DICOM | Yes |
| OsiriX sample data | osirix-viewer.com/resources/dicom-image-library | DICOM | No |

A CT converted to NIfTI keeps its Hounsfield values but loses the modality tag.
MLenz still offers the presets for those files, using the intensity range as a
fallback.

---

## VTK GPU note

If you see a warning about `QVTKRenderWindowInteractor`, upgrade VTK:

```bash
pip install --upgrade vtk
```

Without a discrete GPU, VTK falls back to software rendering — slower but
functional.

---

## Editing the docs

The pages in `docs/` are plain Markdown and are published on the portfolio site.
There is no static-site generator in this repository — edit the Markdown here,
then copy the page to the portfolio. See [`README.md`](README.md) in this folder
for the publishing layout and the conventions that keep the pages portable.
