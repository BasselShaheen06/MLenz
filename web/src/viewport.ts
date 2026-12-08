/**
 * One viewport: a black film with a slice, a crosshair, and the gestures every
 * radiology viewer has — wheel to page, right-drag to window, click to move
 * the crosshair.
 */
import {
  applyWindow,
  extractSlice,
  planeShape,
  sliceSpacing,
  type PlaneSpec,
  type Volume,
  type Window,
} from "./volume";

export interface ViewportCallbacks {
  /** The crosshair lives in the app; the viewport reads and asks to change it. */
  crosshair: () => [number, number, number];
  onCrosshair: (x: number, y: number, z: number) => void;
  onWindow: (window: Window) => void;
}

export class Viewport {
  readonly el: HTMLElement;

  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly valueEl: HTMLElement;
  private readonly sliceEl: HTMLElement;
  private readonly slider: HTMLInputElement;
  private readonly offscreen = document.createElement("canvas");
  private readonly offscreenCtx: CanvasRenderingContext2D;

  private volume: Volume | null = null;
  private window: Window = { center: 0, width: 1 };

  private slice = new Float32Array(0);
  private grey = new Uint8ClampedArray(0);
  private rgba: ImageData | null = null;

  /** Where the image landed inside the canvas, in CSS pixels. */
  private box = { x: 0, y: 0, width: 0, height: 0 };
  private drag: { kind: "window" | "crosshair"; x: number; y: number } | null = null;

  constructor(
    private readonly plane: PlaneSpec,
    private readonly callbacks: ViewportCallbacks,
  ) {
    this.el = document.createElement("article");
    this.el.className = "pane";

    const header = document.createElement("header");
    header.className = "pane-head";

    const title = document.createElement("h2");
    title.textContent = plane.name;
    const meta = document.createElement("span");
    meta.className = "pane-meta";
    this.sliceEl = document.createElement("span");
    this.valueEl = document.createElement("span");
    this.valueEl.className = "pane-value";
    meta.append(this.sliceEl, this.valueEl);
    header.append(title, meta);

    const film = document.createElement("div");
    film.className = "film";

    this.canvas = document.createElement("canvas");
    this.canvas.className = "film-canvas";
    this.canvas.tabIndex = 0;
    this.canvas.setAttribute("role", "img");
    this.canvas.setAttribute("aria-label", `${plane.name} slice`);
    this.ctx = this.canvas.getContext("2d")!;
    this.offscreenCtx = this.offscreen.getContext("2d")!;

    film.append(this.canvas);
    for (const [position, letter] of [
      ["top", plane.orientation[0]],
      ["bottom", plane.orientation[1]],
      ["left", plane.orientation[2]],
      ["right", plane.orientation[3]],
    ] as const) {
      const tag = document.createElement("span");
      tag.className = `edge edge-${position}`;
      tag.textContent = letter;
      film.append(tag);
    }

    const footer = document.createElement("footer");
    footer.className = "pane-foot";
    this.slider = document.createElement("input");
    this.slider.type = "range";
    this.slider.min = "0";
    this.slider.max = "0";
    this.slider.value = "0";
    this.slider.className = "scrub";
    this.slider.setAttribute("aria-label", `${plane.name} slice`);
    footer.append(this.slider);

    this.el.append(header, film, footer);

    this.slider.addEventListener("input", () => {
      this.callbacks.onCrosshair(
        ...this.crosshairWith(this.plane, Number(this.slider.value)),
      );
    });

    this.canvas.addEventListener("wheel", this.onWheel, { passive: false });
    this.canvas.addEventListener("pointerdown", this.onPointerDown);
    this.canvas.addEventListener("pointermove", this.onPointerMove);
    this.canvas.addEventListener("pointerup", this.onPointerUp);
    this.canvas.addEventListener("pointercancel", this.onPointerUp);
    this.canvas.addEventListener("pointerleave", this.onPointerLeave);
    this.canvas.addEventListener("contextmenu", (event) => event.preventDefault());

    new ResizeObserver(() => this.render()).observe(film);
  }

  setVolume(volume: Volume): void {
    this.volume = volume;
    const { rows, cols, slices } = planeShape(volume, this.plane);
    this.slice = new Float32Array(rows * cols);
    this.grey = new Uint8ClampedArray(rows * cols);
    this.rgba = new ImageData(cols, rows);
    for (let i = 3; i < this.rgba.data.length; i += 4) this.rgba.data[i] = 255;
    this.offscreen.width = cols;
    this.offscreen.height = rows;
    this.slider.max = String(Math.max(0, slices - 1));
    this.render();
  }

  setWindow(window: Window): void {
    this.window = window;
    this.render();
  }

  render(): void {
    const volume = this.volume;
    if (!volume) return;

    const { rows, cols, slices } = planeShape(volume, this.plane);
    const crosshair = this.callbacks.crosshair();
    const index = Math.min(slices - 1, Math.max(0, crosshair[this.plane.crosshairAxis]));

    extractSlice(volume, this.plane, index, this.slice);
    applyWindow(this.slice, this.window, this.grey);

    const rgba = this.rgba!;
    const pixels = rgba.data;
    for (let i = 0, p = 0; i < this.grey.length; i += 1, p += 4) {
      const value = this.grey[i];
      pixels[p] = value;
      pixels[p + 1] = value;
      pixels[p + 2] = value;
    }
    this.offscreenCtx.putImageData(rgba, 0, 0);

    this.fit(rows, cols);
    this.paint(rows, cols, crosshair);

    this.sliceEl.textContent = `${index + 1} / ${slices}`;
    if (Number(this.slider.value) !== index) this.slider.value = String(index);
  }

  /** Size the drawing buffer, then letterbox the slice inside it. */
  private fit(rows: number, cols: number): void {
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const width = this.canvas.clientWidth;
    const height = this.canvas.clientHeight;
    if (width === 0 || height === 0) return;

    const bufferWidth = Math.round(width * dpr);
    const bufferHeight = Math.round(height * dpr);
    if (this.canvas.width !== bufferWidth || this.canvas.height !== bufferHeight) {
      this.canvas.width = bufferWidth;
      this.canvas.height = bufferHeight;
    }

    const [colMm, rowMm] = this.volume
      ? sliceSpacing(this.volume, this.plane)
      : [1, 1];
    const physicalWidth = cols * colMm;
    const physicalHeight = rows * rowMm;
    const scale = Math.min(width / physicalWidth, height / physicalHeight);

    this.box = {
      x: (width - physicalWidth * scale) / 2,
      y: (height - physicalHeight * scale) / 2,
      width: physicalWidth * scale,
      height: physicalHeight * scale,
    };
  }

  private paint(
    rows: number,
    cols: number,
    crosshair: [number, number, number],
  ): void {
    const ctx = this.ctx;
    const dpr = this.canvas.width / Math.max(1, this.canvas.clientWidth);
    const { x, y, width, height } = this.box;

    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);

    ctx.imageSmoothingEnabled = true;
    ctx.drawImage(
      this.offscreen,
      0,
      0,
      cols,
      rows,
      x * dpr,
      y * dpr,
      width * dpr,
      height * dpr,
    );

    // Crosshair: where this slice sits relative to the other two.
    const column = crosshair[this.plane.colAxis];
    const rowAxisValue = crosshair[this.plane.rowAxis];
    const row = this.plane.flipRows ? rows - 1 - rowAxisValue : rowAxisValue;
    const xLine = (x + ((column + 0.5) / cols) * width) * dpr;
    const yLine = (y + ((row + 0.5) / rows) * height) * dpr;

    const accent = getComputedStyle(document.documentElement)
      .getPropertyValue("--crosshair")
      .trim();
    ctx.strokeStyle = accent || "#ff4fa3";
    ctx.lineWidth = Math.max(1, Math.round(dpr));
    ctx.globalAlpha = 0.85;
    ctx.beginPath();
    ctx.moveTo(xLine, y * dpr);
    ctx.lineTo(xLine, (y + height) * dpr);
    ctx.moveTo(x * dpr, yLine);
    ctx.lineTo((x + width) * dpr, yLine);
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  /** Ask the app for the value under a pointer position. */
  private valueAt(event: PointerEvent): {
    col: number;
    row: number;
    value: number;
  } | null {
    const volume = this.volume;
    if (!volume) return null;
    const rect = this.canvas.getBoundingClientRect();
    const px = event.clientX - rect.left;
    const py = event.clientY - rect.top;
    const { x, y, width, height } = this.box;
    if (px < x || py < y || px > x + width || py > y + height) return null;

    const { rows, cols } = planeShape(volume, this.plane);
    const col = Math.min(cols - 1, Math.floor(((px - x) / width) * cols));
    const row = Math.min(rows - 1, Math.floor(((py - y) / height) * rows));
    return { col, row, value: this.slice[row * cols + col] };
  }

  private crosshairWith(
    plane: PlaneSpec,
    index: number,
  ): [number, number, number] {
    const next = [...this.callbacks.crosshair()] as [number, number, number];
    next[plane.crosshairAxis] = index;
    return next;
  }

  private onWheel = (event: WheelEvent): void => {
    event.preventDefault();
    if (!this.volume) return;
    const { slices } = planeShape(this.volume, this.plane);
    const current = this.callbacks.crosshair()[this.plane.crosshairAxis];
    const step = event.deltaY > 0 ? 1 : -1;
    const next = Math.min(slices - 1, Math.max(0, current + step));
    if (next === current) return;
    this.callbacks.onCrosshair(...this.crosshairWith(this.plane, next));
  };

  private onPointerDown = (event: PointerEvent): void => {
    if (!this.volume) return;
    this.canvas.setPointerCapture(event.pointerId);

    if (event.button === 2 || (event.button === 0 && event.shiftKey)) {
      this.drag = { kind: "window", x: event.clientX, y: event.clientY };
      this.canvas.classList.add("is-windowing");
      event.preventDefault();
      return;
    }
    if (event.button === 0) {
      this.drag = { kind: "crosshair", x: event.clientX, y: event.clientY };
    }
  };

  private onPointerMove = (event: PointerEvent): void => {
    const volume = this.volume;
    if (!volume) return;

    if (this.drag?.kind === "window") {
      // A window can be dragged across its whole useful range in about 250 px:
      // fine control near the current values, no need to cross the screen.
      const span = Math.max(1, volume.max - volume.min);
      const dx = event.clientX - this.drag.x;
      const dy = event.clientY - this.drag.y;
      this.drag.x = event.clientX;
      this.drag.y = event.clientY;
      const current = this.window;
      this.callbacks.onWindow({
        center: current.center + (dy * span) / 250,
        width: Math.max(1, current.width + (dx * span) / 250),
      });
      return;
    }

    const hit = this.valueAt(event);
    if (!hit) {
      this.valueEl.textContent = "";
      return;
    }

    if (this.drag?.kind === "crosshair") {
      const moved =
        Math.abs(event.clientX - this.drag.x) + Math.abs(event.clientY - this.drag.y);
      if (moved > 3) this.moveCrosshair(hit.col, hit.row);
    }

    const unit = volume.unit ? ` ${volume.unit}` : "";
    this.valueEl.textContent = `${Math.round(hit.value)}${unit}`;
  };

  private onPointerUp = (event: PointerEvent): void => {
    if (this.drag?.kind === "crosshair") {
      const hit = this.valueAt(event);
      if (hit) this.moveCrosshair(hit.col, hit.row);
    }
    this.drag = null;
    this.canvas.classList.remove("is-windowing");
    if (this.canvas.hasPointerCapture(event.pointerId)) {
      this.canvas.releasePointerCapture(event.pointerId);
    }
  };

  private onPointerLeave = (): void => {
    if (!this.drag) this.valueEl.textContent = "";
  };

  /** A click or drag inside a slice sets the two axes that slice shows. */
  private moveCrosshair(col: number, row: number): void {
    const next = [...this.callbacks.crosshair()] as [number, number, number];
    next[this.plane.colAxis] = col;
    next[this.plane.rowAxis] = this.plane.flipRows
      ? this.volume!.size[this.plane.rowAxis] - 1 - row
      : row;
    this.callbacks.onCrosshair(...next);
  }
}
