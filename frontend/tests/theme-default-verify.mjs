import { openChrome } from "./chrome.mjs";

const browser = await openChrome();
try {
  await browser.call("Page.navigate", { url: "http://127.0.0.1:5173/" });
  await browser.until("document.readyState === 'complete' && !!document.querySelector('#themeSelect')");
  await browser.call("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await browser.evaluate("localStorage.removeItem('signa-theme'); location.reload(); true");
  await browser.until("document.readyState === 'complete' && document.body.dataset.theme === 'light' && document.querySelector('#themeSelect').value === 'light'");
  console.log(JSON.stringify({ defaultTheme: await browser.evaluate("document.body.dataset.theme"), selectedTheme: await browser.evaluate("document.querySelector('#themeSelect').value"), prefersColorScheme: "dark", savedTheme: await browser.evaluate("localStorage.getItem('signa-theme')") }, null, 2));
} finally {
  await browser.close();
}
