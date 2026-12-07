import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { openChrome } from "./chrome.mjs";
const axeSource = await readFile(new URL("../node_modules/axe-core/axe.min.js", import.meta.url), "utf8");

const base = "http://127.0.0.1:5173/";
const themes = ["dark", "light", "high-contrast"];
const widths = [360, 414, 768, 1024, 1280, 1440, 1920];
const outDir = join(process.cwd(), "..", "..", ".migration-work", "design");
await mkdir(outDir, { recursive: true });
const browser = await openChrome();
try {
  console.log("browser ready");
  await browser.call("Page.navigate", { url: base });
  console.log("navigated");
  await browser.until("document.readyState === 'complete' && !!document.querySelector('#signPage')");
  console.log("loaded");
  const checks = [];
  for (const width of widths) {
    await browser.call("Emulation.setDeviceMetricsOverride", { width, height: 900, deviceScaleFactor: 1, mobile: width < 600 });
    for (const theme of themes) {
      await browser.evaluate(`(() => { const s=document.querySelector('#themeSelect'); s.value=${JSON.stringify(theme)}; s.dispatchEvent(new Event('change',{bubbles:true})); return document.body.dataset.theme; })()`);
      await browser.until(`document.body.dataset.theme === ${JSON.stringify(theme)}`);
      const screenshot = await browser.call("Page.captureScreenshot", { format: "png", captureBeyondViewport: true });
      await writeFile(join(outDir, `sig-na-${width}-${theme}.png`), Buffer.from(screenshot.data, "base64"));
      checks.push(`${width}px ${theme}`);
    }
  }
  console.log("screenshots complete");
  await browser.call("Runtime.evaluate", { expression: axeSource, awaitPromise: true });
  console.log("axe loaded");
  const axeViolations = await browser.evaluate("(async()=>{ const r=await axe.run(document,{runOnly:{type:'tag',values:['wcag2a','wcag2aa']}}); return r.violations.map(v=>({id:v.id,impact:v.impact,nodes:v.nodes.map(n=>({target:n.target,summary:n.failureSummary}))})); })()");
  const keyboardStops = {};
  for (const page of ["signPage", "speechPage", "testPage"]) {
    await browser.evaluate(`document.querySelector('[data-page=${JSON.stringify(page)}]').click()`);
    const focusIds = [];
    await browser.evaluate("document.body.focus()");
    for (let i = 0; i < 60; i++) {
      await browser.call("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9 });
      await browser.call("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9 });
      focusIds.push(await browser.evaluate("document.activeElement?.id || document.activeElement?.tagName || ''"));
    }
    keyboardStops[page] = [...new Set(focusIds.filter(Boolean))];
  }
  const result = { screenshots: checks, axeViolations, keyboardStops, consoleErrors: browser.errors };
  await writeFile(join(outDir, "design-verify.json"), JSON.stringify(result, null, 2));
  console.log(JSON.stringify(result, null, 2));
} finally {
  await browser.close();
}
