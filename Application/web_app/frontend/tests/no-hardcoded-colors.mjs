import { readdir, readFile } from "node:fs/promises";
import { join } from "node:path";

const root = join(process.cwd(), "src");
const colorPattern = /#[0-9a-f]{3,8}\b|\b(?:rgba?|hsla?)\s*|\b(?:white|black|red|blue|green|orange|purple|teal|cyan)\b(?!-)/gi;
const files = [];
async function walk(dir) {
  for (const entry of await readdir(dir, { withFileTypes: true })) {
    const path = join(dir, entry.name);
    if (entry.isDirectory()) await walk(path);
    else if (/\.(css|jsx|js)$/.test(entry.name)) files.push(path);
  }
}
await walk(root);
const violations = [];
for (const file of files) {
  if (file.endsWith("tokens.css")) continue;
  const text = await readFile(file, "utf8");
  for (const match of text.matchAll(colorPattern)) violations.push({ file, value: match[0] });
}
if (violations.length) {
  console.error(JSON.stringify(violations, null, 2));
  process.exit(1);
}
console.log(`No hard-coded colour literals outside src/tokens.css (${files.length - 1} files checked).`);
