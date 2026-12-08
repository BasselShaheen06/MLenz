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
  Individual files work everywhere.
- **DICOM.** Instances must have a valid file-meta group length; GDCM rejects
  files that some desktop readers accept. Multi-frame and single-frame series
  both work.
- **Memory.** A volume lives in memory as its native type. A 512×512×400 CT is
  about 200 MB before the canvas copies, which is fine on a laptop and not
  fine on a phone.
