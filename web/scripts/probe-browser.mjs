/**
 * Load a page headlessly, wait for an expression, optionally screenshot.
 *
 *   node scripts/probe-browser.mjs <url> [expression] [timeoutMs] [--shot out.png]
 */
import { launch } from "./cdp.mjs";

const [url, expression = "document.body.innerText", timeoutArg = "45000"] =
  process.argv.slice(2);
const shotIndex = process.argv.indexOf("--shot");
const shotPath = shotIndex > -1 ? process.argv[shotIndex + 1] : null;

const browser = await launch();
try {
  await browser.goto(url);
  const value = await browser.waitFor(expression, Number(timeoutArg));
  console.log(typeof value === "string" ? value : JSON.stringify(value, null, 2));
  if (shotPath) await browser.screenshot(shotPath);
} catch (error) {
  console.error(error instanceof Error ? error.message : error);
  process.exitCode = 1;
} finally {
  if (browser.logs.length) console.log("\n--- console ---\n" + browser.logs.join("\n"));
  await browser.close();
}
