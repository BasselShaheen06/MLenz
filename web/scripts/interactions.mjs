/**
 * Drive the real page with real mouse events and report what changed.
 *
 * This is the browser equivalent of the desktop's headless GUI checks: it
 * proves the gestures work, not just that the page renders.
 *
 *   node scripts/interactions.mjs [http://localhost:5173/]
 *   node scripts/interactions.mjs --shot-dir <dir>
 */
import { launch } from "./cdp.mjs";

const base = process.argv[2]?.startsWith("http") ? process.argv[2] : "http://localhost:5173/";
const shotFlag = process.argv.indexOf("--shot-dir");
const shotDir = shotFlag > -1 ? process.argv[shotFlag + 1] : null;

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const results = {};

const browser = await launch({ width: 1440, height: 900 });
try {
  await browser.goto(base);
  await browser.waitFor("!!document.querySelector('#sample-ct')");

  // 0. An unsupported file is refused with an explanation, and nothing loads.
  await browser.evaluate(`(() => {
    const data = new DataTransfer();
    data.items.add(new File(["not an image"], "notes.txt", { type: "text/plain" }));
    window.dispatchEvent(
      new DragEvent("drop", { dataTransfer: data, bubbles: true, cancelable: true }),
    );
  })()`);
  await sleep(400);
  results.rejected = await browser.evaluate("document.querySelector('#status').textContent");
  results.rejectedStayedEmpty = await browser.evaluate(
    "document.querySelector('#grid').hidden",
  );

  // 1. Load the CT sample.
  await browser.evaluate("document.querySelector('#sample-ct').click()");
  await browser.waitFor("!document.querySelector('#grid').hidden", 30000);
  results.loaded = await browser.evaluate("document.querySelector('#info-size').textContent");

  const paneText = (index) =>
    browser.evaluate(
      `document.querySelectorAll('.pane-meta')[${index}].textContent.trim()`,
    );
  const readout = () => browser.evaluate("document.querySelector('#readout').textContent");
  const value = (index) =>
    browser.evaluate(`document.querySelectorAll('.pane-value')[${index}].textContent`);

  // 2. Wheel walks slices.
  const axial = await browser.centre(".pane .film-canvas", 0);
  results.wheelBefore = await paneText(0);
  await browser.wheel(axial.x, axial.y, 120);
  await sleep(200);
  results.wheelAfter = await paneText(0);

  // 3. Hover reports the value under the cursor.
  await browser.move(axial.x, axial.y);
  await sleep(150);
  results.hover = await value(0);

  // 4. Right-drag changes the window.
  results.windowBefore = await readout();
  await browser.drag(axial.x, axial.y, axial.x + 70, axial.y + 25, "right");
  await sleep(200);
  results.windowAfter = await readout();

  // 5. Clicking a coronal point moves the crosshair, so the axial slice moves.
  const axialSliceBefore = await paneText(0);
  const coronal = await browser.centre(".pane .film-canvas", 1);
  await browser.click(coronal.x, coronal.y + 70);
  await sleep(200);
  results.axialAfterCoronalClick = `${axialSliceBefore} -> ${await paneText(0)}`;

  // 6. A presets dropdown applies a clinical window.
  await browser.evaluate(`(() => {
    const select = document.querySelector('#preset');
    select.value = 'Bone';
    select.dispatchEvent(new Event('change'));
  })()`);
  await sleep(200);
  results.preset = await readout();

  if (shotDir) {
    await browser.evaluate("document.querySelector('[data-mode=light]').click()");
    await sleep(250);
    await browser.screenshot(`${shotDir}\\web-ct-light.png`);
    await browser.evaluate("document.querySelector('[data-mode=dark]').click()");
    await sleep(250);
    await browser.screenshot(`${shotDir}\\web-ct-dark.png`);
    await browser.evaluate("document.querySelector('[data-mode=light]').click()");
    await sleep(200);
  }

  // 7. The NIfTI path.
  await browser.goto(base);
  await browser.waitFor("!!document.querySelector('#sample-mr')");
  await browser.evaluate("document.querySelector('#sample-mr').click()");
  await browser.waitFor("!document.querySelector('#grid').hidden", 30000);
  results.nifti = {
    size: await browser.evaluate("document.querySelector('#info-size').textContent"),
    range: await browser.evaluate("document.querySelector('#info-range').textContent"),
    presetDisabled: await browser.evaluate("document.querySelector('#preset').disabled"),
  };
  if (shotDir) await browser.screenshot(`${shotDir}\\web-mr-light.png`);
} catch (error) {
  results.error = error instanceof Error ? error.message : String(error);
  process.exitCode = 1;
} finally {
  console.log(JSON.stringify(results, null, 2));
  if (browser.logs.length) console.log("\n--- console ---\n" + browser.logs.join("\n"));
  await browser.close();
}
