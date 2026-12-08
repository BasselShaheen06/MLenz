/**
 * The app: loading, palette, and the little state that ties the panes
 * together. All three panes share one crosshair and one window, which is what
 * makes moving in one plane move the others.
 */
import { setPipelinesBaseUrl } from "itk-wasm";
import { readImage } from "@itk-wasm/image-io";
import { readImageDicomFileSeries } from "@itk-wasm/dicom";

import "./styles.css";
import { applyTheme, type Theme } from "./tokens";
import {
  PLANES,
  PRESETS,
  formatWindow,
  fromImage,
  fullWindow,
  looksLikeCt,
  type Volume,
  type Window,
} from "./volume";
import { Viewport } from "./viewport";

// The wasm pipelines are copied into public/pipelines by scripts/sync-assets.
// Resolving them next to the page keeps the demo embeddable under any path.
setPipelinesBaseUrl(new URL("pipelines/", document.baseURI).href);

const THEME_KEY = "mlenz-theme";
const SAMPLE_CT = "samples/sample_ct_head.dcm";
const SAMPLE_MR = "samples/sub-0003_T1w.nii.gz";

function must<T extends HTMLElement>(selector: string): T {
  const element = document.querySelector<T>(selector);
  if (!element) throw new Error(`missing element: ${selector}`);
  return element;
}

const start = must<HTMLElement>("#start");
const grid = must<HTMLElement>("#grid");
const statusLine = must<HTMLElement>("#status");
const readout = must<HTMLElement>("#readout");
const presetSelect = must<HTMLSelectElement>("#preset");
const resetButton = must<HTMLButtonElement>("#reset");
const fileInput = must<HTMLInputElement>("#file-input");
const folderInput = must<HTMLInputElement>("#folder-input");
const drop = must<HTMLElement>("#drop");

const info = {
  name: must<HTMLElement>("#info-name"),
  size: must<HTMLElement>("#info-size"),
  spacing: must<HTMLElement>("#info-spacing"),
  range: must<HTMLElement>("#info-range"),
  window: must<HTMLElement>("#info-window"),
};

const state = {
  volume: null as Volume | null,
  crosshair: [0, 0, 0] as [number, number, number],
  window: { center: 0, width: 1 } as Window,
};

const viewports = PLANES.map(
  (plane) =>
    new Viewport(plane, {
      crosshair: () => state.crosshair,
      onCrosshair: (x, y, z) => {
        state.crosshair = [x, y, z];
        refresh();
      },
      onWindow: (window) => {
        state.window = window;
        refresh();
      },
    }),
);

for (const viewport of viewports) grid.insertBefore(viewport.el, grid.querySelector(".pane.info"));

// ── theme ──────────────────────────────────────────────────────────────────

function preferredTheme(): Theme {
  const stored = localStorage.getItem(THEME_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function setTheme(theme: Theme): void {
  applyTheme(theme);
  for (const button of document.querySelectorAll<HTMLButtonElement>("[data-mode]")) {
    button.setAttribute("aria-pressed", String(button.dataset.mode === theme));
  }
  localStorage.setItem(THEME_KEY, theme);
  // The crosshair colour is read from CSS when painting, so a theme switch is
  // a repaint, not a rebuild.
  refresh();
}

// ── rendering ──────────────────────────────────────────────────────────────

function refresh(): void {
  const volume = state.volume;
  if (!volume) return;
  for (const viewport of viewports) viewport.setWindow(state.window);
  readout.textContent = formatWindow(state.window, volume.unit);
  info.window.textContent = formatWindow(state.window, volume.unit);
}

function openVolume(volume: Volume): void {
  state.volume = volume;
  state.crosshair = volume.size.map((size) => Math.floor(size / 2)) as [
    number,
    number,
    number,
  ];
  // A CT is unreadable at full range, so start on soft tissue the way a
  // reading room would. Anything else starts at its own full contrast.
  state.window = looksLikeCt(volume)
    ? { center: 40, width: 400 }
    : fullWindow(volume);

  start.hidden = true;
  grid.hidden = false;
  resetButton.disabled = false;

  for (const viewport of viewports) viewport.setVolume(volume);

  info.name.textContent = volume.name;
  info.size.textContent = `${volume.size.join(" × ")}`;
  info.spacing.textContent = `${volume.spacing
    .map((value) => value.toFixed(2))
    .join(" × ")} mm`;
  info.range.textContent = `${Math.round(volume.min)} … ${Math.round(
    volume.max,
  )}${volume.unit ? ` ${volume.unit}` : ""}`;

  buildPresets(volume);
  refresh();
}

function buildPresets(volume: Volume): void {
  const ct = looksLikeCt(volume);
  presetSelect.innerHTML = "";
  presetSelect.add(new Option(ct ? "Preset" : "Preset — CT only", ""));
  presetSelect.disabled = !ct;
  if (ct) {
    for (const preset of PRESETS) presetSelect.add(new Option(preset.name, preset.name));
  }
}

presetSelect.addEventListener("change", () => {
  const preset = PRESETS.find((candidate) => candidate.name === presetSelect.value);
  if (!preset) return;
  state.window = { center: preset.center, width: preset.width };
  refresh();
});

resetButton.addEventListener("click", () => {
  const volume = state.volume;
  if (!volume) return;
  state.crosshair = volume.size.map((size) => Math.floor(size / 2)) as [
    number,
    number,
    number,
  ];
  state.window = looksLikeCt(volume) ? { center: 40, width: 400 } : fullWindow(volume);
  presetSelect.value = "";
  refresh();
});

// ── status ─────────────────────────────────────────────────────────────────

function setStatus(message: string, kind: "info" | "error" | "busy" = "info"): void {
  statusLine.textContent = message;
  statusLine.classList.toggle("is-error", kind === "error");
  for (const button of document.querySelectorAll<HTMLButtonElement>("button")) {
    if (button.id === "reset") continue;
    button.disabled = kind === "busy";
  }
  if (kind !== "busy") {
    resetButton.disabled = state.volume === null;
    presetSelect.disabled = state.volume === null || !looksLikeCt(state.volume);
  }
}

function describeError(error: unknown): string {
  if (error instanceof Error) return error.message;
  return `the reader stopped with code ${String(error)}, which usually means the file is not a valid image`;
}

// ── loading ────────────────────────────────────────────────────────────────

/** Anything without a known image extension is probably a DICOM instance. */
function isDicom(file: File): boolean {
  const name = file.name.toLowerCase();
  if (name.endsWith(".dcm") || name.endsWith(".dicom")) return true;
  return !/\.(nii|nii\.gz|nrrd|mha|mhd|png|jpe?g|tiff?)$/.test(name);
}

async function load(files: File[]): Promise<void> {
  if (!files.length) return;

  setStatus("Reading…", "busy");
  try {
    const dicoms = files.filter(isDicom);
    let volume: Volume;

    if (dicoms.length) {
      const result = await readImageDicomFileSeries({
        inputImages: dicoms,
        // One file is a multi-frame instance; a folder is already a series and
        // GDCM sorts it by position.
        singleSortedSeries: dicoms.length === 1,
      });
      volume = fromImage(result.outputImage, dicoms[0].name, "HU");
    } else {
      const file = files[0];
      const { image } = await readImage(file);
      volume = fromImage(image, file.name, "");
    }

    openVolume(volume);
    setStatus(
      `${volume.name} — ${volume.size.join(" × ")} voxels, ${files.length} file${
        files.length === 1 ? "" : "s"
      } read locally`,
    );
  } catch (error) {
    setStatus(`Could not open that study: ${describeError(error)}.`, "error");
  }
}

async function loadSample(path: string, name: string): Promise<void> {
  setStatus(`Fetching the sample ${name}…`, "busy");
  try {
    const response = await fetch(new URL(path, document.baseURI));
    if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
    await load([new File([await response.blob()], name)]);
  } catch (error) {
    setStatus(`Could not load the sample: ${describeError(error)}.`, "error");
  }
}

/** Collect files from a drop, including the contents of dropped folders. */
async function filesFromTransfer(transfer: DataTransfer): Promise<File[]> {
  const entries = Array.from(transfer.items)
    .filter((item) => item.kind === "file")
    .map((item) => item.webkitGetAsEntry?.() ?? null);

  if (!entries.length || entries.every((entry) => entry === null)) {
    return Array.from(transfer.files);
  }

  const files: File[] = [];
  for (const entry of entries) if (entry) await walkEntry(entry, files);
  return files;
}

async function walkEntry(entry: FileSystemEntry, into: File[]): Promise<void> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => {
      (entry as FileSystemFileEntry).file(resolve, reject);
    });
    into.push(file);
    return;
  }
  if (!entry.isDirectory) return;

  const reader = (entry as FileSystemDirectoryEntry).createReader();
  // readEntries hands back at most 100 children per call, so ask until empty.
  for (;;) {
    const batch = await new Promise<FileSystemEntry[]>((resolve, reject) => {
      reader.readEntries(resolve, reject);
    });
    if (!batch.length) break;
    for (const child of batch) await walkEntry(child, into);
  }
}

// ── wiring ─────────────────────────────────────────────────────────────────

for (const button of document.querySelectorAll<HTMLButtonElement>("[data-mode]")) {
  button.addEventListener("click", () => setTheme(button.dataset.mode as Theme));
}

const openFilePicker = () => fileInput.click();
must<HTMLButtonElement>("#open").addEventListener("click", openFilePicker);
must<HTMLButtonElement>("#start-open").addEventListener("click", openFilePicker);
must<HTMLButtonElement>("#start-folder").addEventListener("click", () => folderInput.click());

fileInput.addEventListener("change", () => {
  void load(Array.from(fileInput.files ?? []));
  fileInput.value = "";
});

folderInput.addEventListener("change", () => {
  void load(Array.from(folderInput.files ?? []));
  folderInput.value = "";
});

must<HTMLButtonElement>("#sample-ct").addEventListener("click", () => {
  void loadSample(SAMPLE_CT, "sample_ct_head.dcm");
});
must<HTMLButtonElement>("#sample-mr").addEventListener("click", () => {
  void loadSample(SAMPLE_MR, "sub-0003_T1w.nii.gz");
});

window.addEventListener("dragover", (event) => {
  event.preventDefault();
  drop.classList.add("is-over");
});
window.addEventListener("dragleave", () => drop.classList.remove("is-over"));
window.addEventListener("drop", (event) => {
  event.preventDefault();
  drop.classList.remove("is-over");
  const transfer = event.dataTransfer;
  if (!transfer) return;
  void filesFromTransfer(transfer).then(load);
});

setTheme(preferredTheme());
setStatus("Ready — open a study, or try one of the samples.");
