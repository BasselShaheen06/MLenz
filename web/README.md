# MLenz for the browser

The same viewer, reduced to what a browser can do well: multiplanar
reconstruction, windowing and a linked crosshair, for CT and MRI. No install,
no upload — the files are read in the tab with WebAssembly.

This exists because the desktop build is a 200 MB download. The web build is a
few megabytes and can be embedded in the portfolio.

## Running it

```sh
cd web
npm install
npm run dev        # http://localhost:5173
```

`npm run dev` copies the itk-wasm pipelines and the sample volumes into
`public/` first (`scripts/sync-assets.mjs`); both are gitignored because they
are artefacts, not sources.

```sh
npm run build      # type-check, then bundle into dist/
npm run preview    # serve dist/ the way a static host would
```

To deploy, copy `dist/` to a static host. Asset URLs are relative
(`base: "./"`), so it can live under a subdirectory such as
`/static/MLenz/app/`.

## What it reads

| Format | How to open it | Notes |
| --- | --- | --- |
| **NIfTI** | a `.nii` or `.nii.gz` file | The most reliable path; one file per volume. |
| **DICOM** | a `.dcm`/`.ima` file, or a folder of slices | Multi-frame files work, and extensionless series files are recognised by their `DICM` header. Folders need Chrome or Edge. |
| **NRRD / MetaImage** | a `.nrrd`, `.mha` or `.mhd` file | Three-dimensional volumes only. |

Anything else — PNG, JPEG, a zip, a PDF — is refused before a reader starts,
with a message that names the supported formats. This is a volume viewer, not
a picture viewer, and a 2-D image would give one axial slice with empty
coronal and sagittal planes.

## Where to get data

The repository's sample CT is synthetic, which is useful for a smoke test but
not for judging the viewer. These sites host public, anonymised studies:

### DICOM series

| Source | What is there |
| --- | --- |
| [The Cancer Imaging Archive](https://www.cancerimagingarchive.net/collections/) | The reference archive: hundreds of CT, MR and PET collections, usually one zip per study. Some need a free account. |
| [OsiriX DICOM image library](https://www.osirix-viewer.com/resources/dicom-image-library/) | Small teaching sets, one per modality, direct download. |
| [Barre's medical samples](https://barre.dev/medical/samples/) | CT and MR series as zips, no account. |
| [DICOM Library](https://www.dicomlibrary.com/) | Anonymised studies shared by users; a free account is needed to download. |

### Single DICOM files

| Source | What is there |
| --- | --- |
| [Rubo Medical sample files](https://www.rubomedical.com/dicom_files/) | A handful of individual instances (CT, MR, CR) — good for checking one file at a time. |
| [pydicom test files](https://github.com/pydicom/pydicom/tree/main/src/pydicom/data/test_files) | Tiny `.dcm` files kept in the repository: `CT_small.dcm`, `MR_small.dcm` and friends. |

### NIfTI and ready-made volumes

| Source | What is there |
| --- | --- |
| [NIfTI-1 sample data (NIH)](https://nifti.nimh.nih.gov/nifti-1/data) | The canonical small test volumes, such as `avg152T1_LR_nifti.nii.gz`. |
| [3D Slicer testing data](https://github.com/Slicer/SlicerTestingData/releases) | `MRHead`, `CTChest` and other volumes in NRRD/NIfTI. |
| [BrainWeb](https://brainweb.bic.mni.mcgill.ca/brainweb/) | Simulated brain MRI and CT — no patient data at all. |
| [OpenNeuro](https://openneuro.org/) | Open MRI datasets, often large. Useful once the small samples feel too easy. |

These are third-party sites with their own licences; check the terms before
reusing a study in teaching material, and never upload patient data to a
public sharing service. MLenz itself never uploads anything — you open the
downloaded file or folder from the page.

## Checking it

`scripts/interactions.mjs` drives a real headless Chrome with real mouse
events: it loads the sample CT, wheels a slice, right-drags the window, clicks
a coronal point to move the crosshair, applies a preset, then loads the MRI.
It prints what changed, so a broken gesture fails loudly.

```sh
npm run dev                                   # in one terminal
node scripts/interactions.mjs                 # in another
node scripts/interactions.mjs --shot-dir %TEMP%
```

`scripts/probe-browser.mjs` is the smaller tool: load a URL, wait for an
expression, screenshot.

Both use the Chrome or Edge already installed — no browser download.

## How it works

| Concern | Desktop | Browser |
| --- | --- | --- |
| Decoding | SimpleITK | itk-wasm (GDCM for DICOM, plus NIfTI/NRRD) |
| Slicing | NumPy | strided copies over the ITK buffer (`src/volume.ts`) |
| Rendering | pyqtgraph | a canvas per viewport (`src/viewport.ts`) |
| Windowing | `core/windowing.py` | the same centre/width maths in `src/volume.ts` |
| Colours | `ui/tokens.json` | the same file, read at build time |

The plane table in `src/volume.ts` mirrors `mlenz/core/geometry.py`: which
axis a plane walks, which axes become columns and rows, where the row axis is
flipped, and which anatomical letters go on which edge.

## Limits

- **Range, not the whole app.** MPR and windowing only. No 3D, annotations or
  measurements yet.
- **Folders.** Picking a directory needs `webkitdirectory`, which Chromium
  browsers have and Firefox does not. Dropping a folder uses the same API.
  Individual files work everywhere; a NIfTI or NRRD file is opened one at a
  time, and a selection that mixes formats is refused rather than guessed at.
- **DICOM.** Instances must have a valid file-meta group length; GDCM rejects
  files that some desktop readers accept. Multi-frame and single-frame series
  both work.
- **Memory.** A volume lives in memory as its native type. A 512×512×400 CT is
  about 200 MB before the canvas copies, which is fine on a laptop and not
  fine on a phone.
