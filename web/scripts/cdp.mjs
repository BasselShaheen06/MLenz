/**
 * A very small Chrome DevTools Protocol client.
 *
 * Enough to load a page, drive real mouse input, read values out of it and
 * take screenshots. No Playwright, no browser download: it uses the Chrome or
 * Edge already installed.
 */
import { spawn } from "node:child_process";
import { existsSync } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import { join } from "node:path";

const CHROME = [
  "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
  "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
].find((path) => existsSync(path));

export async function launch({ width = 1440, height = 900 } = {}) {
  if (!CHROME) throw new Error("No Chrome or Edge found");

  const profile = await mkdtemp(join(tmpdir(), "mlenz-cdp-"));
  const child = spawn(
    CHROME,
    [
      "--headless=new",
      "--disable-gpu",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-extensions",
      `--user-data-dir=${profile}`,
      "--remote-debugging-port=0",
      "about:blank",
    ],
    { stdio: ["ignore", "pipe", "pipe"] },
  );

  let browserWs = "";
  child.stderr.on("data", (chunk) => {
    const match = chunk.toString().match(/DevTools listening on (ws:\/\/\S+)/);
    if (match) browserWs = match[1];
  });

  const deadline = Date.now() + 20000;
  while (!browserWs && Date.now() < deadline) {
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  if (!browserWs) throw new Error("Chrome never reported a DevTools endpoint");
  const port = new URL(browserWs).port;

  const target = await newTarget(port);
  const socket = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    socket.addEventListener("open", resolve, { once: true });
    socket.addEventListener("error", reject, { once: true });
  });

  let nextId = 1;
  const pending = new Map();
  const logs = [];
  const listeners = new Set();

  socket.addEventListener("message", (event) => {
    const message = JSON.parse(event.data);

    if (message.id && pending.has(message.id)) {
      pending.get(message.id)(message);
      pending.delete(message.id);
      return;
    }
    if (message.method === "Runtime.consoleAPICalled") {
      const text = message.params.args
        .map((arg) => arg.value ?? arg.description ?? arg.type)
        .join(" ");
      logs.push(`[${message.params.type}] ${text}`);
    }
    if (message.method === "Runtime.exceptionThrown") {
      const details = message.params.exceptionDetails;
      logs.push(`[exception] ${details.exception?.description ?? details.text}`);
    }
    if (message.method === "Log.entryAdded") {
      const entry = message.params.entry;
      if (entry.level === "error" && !entry.url?.includes("favicon")) {
        logs.push(`[network] ${entry.text} ${entry.url ?? ""}`);
      }
    }
    for (const listener of listeners) listener(message);
  });

  const send = (method, params = {}) => {
    const id = nextId++;
    socket.send(JSON.stringify({ id, method, params }));
    return new Promise((resolve) => pending.set(id, resolve));
  };

  await send("Runtime.enable");
  await send("Log.enable");
  await send("Network.enable");
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", {
    width,
    height,
    deviceScaleFactor: 1,
    mobile: false,
  });

  /** Run an expression in the page and return its value. */
  async function evaluate(expression) {
    const response = await send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (response.result?.exceptionDetails) {
      throw new Error(
        response.result.exceptionDetails.exception?.description ??
          response.result.exceptionDetails.text,
      );
    }
    return response.result?.result?.value;
  }

  /** Poll an expression until it returns something truthy. */
  async function waitFor(expression, timeoutMs = 30000) {
    const until = Date.now() + timeoutMs;
    while (Date.now() < until) {
      const value = await evaluate(expression);
      if (value) return value;
      await new Promise((resolve) => setTimeout(resolve, 150));
    }
    throw new Error(`timed out waiting for ${expression}`);
  }

  async function goto(url) {
    await send("Page.navigate", { url });
    await new Promise((resolve) => {
      const stop = setTimeout(resolve, 8000);
      const listener = (message) => {
        if (message.method === "Page.loadEventFired") {
          clearTimeout(stop);
          listeners.delete(listener);
          resolve();
        }
      };
      listeners.add(listener);
    });
  }

  /** Centre of the first element matching a selector, in CSS pixels. */
  async function centre(selector, index = 0) {
    const rect = await evaluate(`(() => {
      const el = document.querySelectorAll(${JSON.stringify(selector)})[${index}];
      const r = el.getBoundingClientRect();
      return { x: r.x + r.width / 2, y: r.y + r.height / 2, width: r.width, height: r.height };
    })()`);
    return rect;
  }

  const mouse = (type, x, y, extra = {}) =>
    send("Input.dispatchMouseEvent", { type, x, y, ...extra });

  async function click(x, y, button = "left") {
    await mouse("mousePressed", x, y, { button, clickCount: 1 });
    await mouse("mouseReleased", x, y, { button, clickCount: 1 });
  }

  async function move(x, y, extra = {}) {
    await mouse("mouseMoved", x, y, extra);
  }

  async function wheel(x, y, deltaY) {
    await mouse("mouseWheel", x, y, { deltaX: 0, deltaY });
  }

  async function drag(x0, y0, x1, y1, button = "right") {
    await mouse("mousePressed", x0, y0, { button, clickCount: 1 });
    const steps = 8;
    for (let step = 1; step <= steps; step += 1) {
      await mouse("mouseMoved", x0 + ((x1 - x0) * step) / steps, y0 + ((y1 - y0) * step) / steps, {
        button,
      });
    }
    await mouse("mouseReleased", x1, y1, { button, clickCount: 1 });
  }

  async function screenshot(path) {
    const shot = await send("Page.captureScreenshot", { format: "png" });
    const { writeFile } = await import("node:fs/promises");
    await writeFile(path, Buffer.from(shot.result.data, "base64"));
  }

  async function close() {
    await send("Browser.close").catch(() => {});
    socket.close();
    child.kill();
    await rm(profile, { recursive: true, force: true }).catch(() => {});
  }

  return { send, evaluate, waitFor, goto, centre, click, move, wheel, drag, screenshot, close, logs };
}

async function newTarget(port) {
  for (const method of ["PUT", "GET"]) {
    const response = await fetch(
      `http://127.0.0.1:${port}/json/new?${encodeURIComponent("about:blank")}`,
      { method },
    );
    if (response.ok) return response.json();
  }
  throw new Error("Could not open a tab");
}
