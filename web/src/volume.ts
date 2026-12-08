/**
 * The volume model and the slice maths.
 *
 * itk-wasm hands us a flat typed array in the order an ITK image is stored:
 * x fastest, then y, then z. Everything here keeps that layout, which means a
 * slice is a strided walk rather than ``array[z][y]``. The plane table below
 * is the only place the mapping is written down, mirroring
 * ``mlenz/core/geometry.py``.
 */
import type { Image } from "itk-wasm";

export type Axis = 0 | 1 | 2;

export interface Volume {
  name: string;
  /** Voxels in x-fastest order, already rescaled to real units by the reader. */
  data: ArrayLike<number>;
  size: [number, number, number];
  spacing: [number, number, number];
  min: number;
  max: number;
  /** ``"HU"`` for CT, empty for anything else. */
  unit: "HU" | "";
}

export interface PlaneSpec {
  id: "axial" | "coronal" | "sagittal";
  name: string;
  /** Axis of ``size`` the slice slider walks. */
  sliceAxis: Axis;
  colAxis: Axis;
  rowAxis: Axis;
  flipRows: boolean;
  /** Component of the ``(x, y, z)`` crosshair this plane's slider sets. */
  crosshairAxis: Axis;
  /** Anatomical letters at (top, bottom, left, right). */
  orientation: [string, string, string, string];
}

export const PLANES: PlaneSpec[] = [
  {
    id: "axial",
    name: "Axial",
    sliceAxis: 2,
    colAxis: 0,
    rowAxis: 1,
    flipRows: false,
    crosshairAxis: 2,
    orientation: ["A", "P", "R", "L"],
  },
  {
    id: "coronal",
    name: "Coronal",
    sliceAxis: 1,
    colAxis: 0,
    rowAxis: 2,
    flipRows: true,
    crosshairAxis: 1,
    orientation: ["S", "I", "R", "L"],
  },
  {
    id: "sagittal",
    name: "Sagittal",
    sliceAxis: 0,
    colAxis: 1,
    rowAxis: 2,
    flipRows: true,
    crosshairAxis: 0,
    orientation: ["S", "I", "A", "P"],
  },
];

/** Convert an itk-wasm image into the shape the viewer wants. */
export function fromImage(image: Image, name: string, unit: Volume["unit"]): Volume {
  const size = [image.size[0] ?? 1, image.size[1] ?? 1, image.size[2] ?? 1];
  const spacing = [image.spacing[0] ?? 1, image.spacing[1] ?? 1, image.spacing[2] ?? 1];

  const data = image.data as ArrayLike<number>;
  let min = Infinity;
  let max = -Infinity;
  for (let i = 0; i < data.length; i += 1) {
    const value = data[i];
    if (value < min) min = value;
    if (value > max) max = value;
  }

  return {
    name,
    data,
    size: size as [number, number, number],
    spacing: spacing as [number, number, number],
    min,
    max,
    unit,
  };
}

/** Voxel strides for the x-fastest layout. */
export function strides(volume: Volume): [number, number, number] {
  const [sx, sy] = volume.size;
  return [1, sx, sx * sy];
}

/** Number of rows and columns a plane shows, and its slice count. */
export function planeShape(volume: Volume, plane: PlaneSpec) {
  return {
    rows: volume.size[plane.rowAxis],
    cols: volume.size[plane.colAxis],
    slices: volume.size[plane.sliceAxis],
  };
}

/**
 * Copy one slice out of the volume, oriented for display.
 *
 * ``flipRows`` reverses the row axis because coronal and sagittal images are
 * conventionally drawn with superior at the top.
 */
export function extractSlice(
  volume: Volume,
  plane: PlaneSpec,
  index: number,
  out: Float32Array,
): void {
  const stride = strides(volume);
  const { rows, cols } = planeShape(volume, plane);
  const data = volume.data;
  const base = index * stride[plane.sliceAxis];
  const rowStride = stride[plane.rowAxis];
  const colStride = stride[plane.colAxis];

  for (let row = 0; row < rows; row += 1) {
    const source = base + (plane.flipRows ? rows - 1 - row : row) * rowStride;
    const target = row * cols;
    for (let col = 0; col < cols; col += 1) {
      out[target + col] = data[source + col * colStride];
    }
  }
}

/** Physical size of a slice as ``(column, row)`` millimetres. */
export function sliceSpacing(volume: Volume, plane: PlaneSpec): [number, number] {
  return [volume.spacing[plane.colAxis], volume.spacing[plane.rowAxis]];
}

// ── windowing ──────────────────────────────────────────────────────────────

export interface Window {
  center: number;
  width: number;
}

export interface Preset extends Window {
  name: string;
}

/** Clinical CT windows, identical to ``windowing.PRESETS``. */
export const PRESETS: Preset[] = [
  { name: "Brain", center: 40, width: 80 },
  { name: "Bone", center: 400, width: 1800 },
  { name: "Lung", center: -600, width: 1500 },
  { name: "Soft tissue", center: 40, width: 400 },
  { name: "Angio", center: 300, width: 600 },
];

/**
 * A CT is recognisable without metadata: air in the field of view sits near
 * -1000 HU, which no MR contrast reaches.
 */
export function looksLikeCt(volume: Volume): boolean {
  return volume.unit === "HU" || (volume.min <= -200 && volume.max >= 400);
}

export function fullWindow(volume: Volume): Window {
  return {
    center: (volume.min + volume.max) / 2,
    width: Math.max(1, volume.max - volume.min),
  };
}

/** Map raw voxels to grey levels, clamped to the window. */
export function applyWindow(
  slice: Float32Array,
  window: Window,
  out: Uint8ClampedArray,
): void {
  const low = window.center - window.width / 2;
  const scale = 255 / Math.max(1e-6, window.width);
  for (let i = 0; i < slice.length; i += 1) {
    const value = (slice[i] - low) * scale;
    out[i] = value <= 0 ? 0 : value >= 255 ? 255 : value;
  }
}

/** Describe a window the way a radiologist would read it. */
export function formatWindow(window: Window, unit: Volume["unit"]): string {
  const suffix = unit ? ` ${unit}` : "";
  return `W ${compact(window.width)}${suffix} · L ${compact(window.center)}${suffix}`;
}

/** MR intensities run to tens of thousands; nobody reads the last four digits. */
function compact(value: number): string {
  if (Math.abs(value) >= 10000) return `${(value / 1000).toFixed(1)}k`;
  return String(Math.round(value));
}
