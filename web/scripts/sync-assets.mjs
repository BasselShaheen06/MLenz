/**
 * Copy the itk-wasm pipelines and the demo volumes into public/.
 *
 * The wasm bundles live in node_modules and the sample CT/NIfTI live in the
 * Python project. Copying keeps the deployed site self-contained: no CDN, no
 * node_modules, no parent-directory fetch at runtime.
 */
import { cp, mkdir, rm, stat } from "node:fs/promises";
import { resolve } from "node:path";

const root = resolve(import.meta.dirname, "..");
const project = resolve(root, "..");
const pipelinesOut = resolve(root, "public", "pipelines");
const samplesOut = resolve(root, "public", "samples");

/**
 * [package, pipeline name].
 *
 * itk-wasm ships each pipeline as a flat pair next to its siblings:
 * ``<name>.js`` (the emscripten loader) and ``<name>.wasm.zst`` (the binary).
 * Both have to land in the same directory on the site.
 */
const pipelines = [
  ["@itk-wasm/image-io", "nifti-read-image"],
  ["@itk-wasm/image-io", "nrrd-read-image"],
  ["@itk-wasm/image-io", "vtk-read-image"],
  ["@itk-wasm/image-io", "gdcm-read-image"],
  ["@itk-wasm/image-io", "png-read-image"],
  ["@itk-wasm/image-io", "jpeg-read-image"],
  ["@itk-wasm/image-io", "tiff-read-image"],
  ["@itk-wasm/dicom", "read-image-dicom-file-series"],
  ["@itk-wasm/dicom", "read-dicom-tags"],
];

/** [source in the Python project, name on the site] */
const samples = [
  [resolve(project, "samples", "sample_ct_head.dcm"), "sample_ct_head.dcm"],
  [resolve(project, "Dataset", "sub-0003_T1w.nii.gz"), "sub-0003_T1w.nii.gz"],
];

await rm(pipelinesOut, { recursive: true, force: true });
await mkdir(pipelinesOut, { recursive: true });
await mkdir(samplesOut, { recursive: true });

for (const [pkg, name] of pipelines) {
  let copied = 0;
  for (const file of [`${name}.js`, `${name}.wasm.zst`]) {
    const from = resolve(root, "node_modules", pkg, "dist", "pipelines", file);
    try {
      await stat(from);
    } catch {
      continue;
    }
    await cp(from, resolve(pipelinesOut, file));
    copied += 1;
  }
  if (!copied) console.warn(`skip ${pkg}/${name}: not installed`);
}

for (const [from, name] of samples) {
  try {
    await stat(from);
  } catch {
    console.warn(`skip sample ${name}: not found at ${from}`);
    continue;
  }
  await cp(from, resolve(samplesOut, name));
}

console.log(`pipelines -> public/pipelines, samples -> public/samples`);
