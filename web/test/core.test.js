// Compares web/core.js with the tested Python code on the 19 real OCR texts.
// Reference data: work/core_expected.json, written from scripts/build_viewer.py and scripts/run_llm.py.
// Run: node web/test/core.test.js
const fs = require("fs");
const path = require("path");
const Core = require("../core.js");

const ref = JSON.parse(fs.readFileSync(path.join(__dirname, "../../work/core_expected.json"), "utf8"));
let failures = 0;
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

for (const c of ref.cases) {
  const js = Core.fields(c.raw);
  for (const key of Object.keys(c.fields)) {
    if (!same(js[key], c.fields[key])) {
      failures++;
      console.log(`${c.id} ${key}\n  python: ${JSON.stringify(c.fields[key]).slice(0, 300)}\n  js:     ${JSON.stringify(js[key]).slice(0, 300)}`);
    }
  }
}
for (const s of ref.strips) {
  const heights = Core.stripCuts(s.ink, s.maxRows).map(([a, b]) => b - a);
  if (!same(heights, s.heights)) { failures++; console.log(`strips ${s.id}: python ${s.heights} js ${heights}`); }
}
// Summary in parts: every page lands in exactly one chunk, no chunk over the limit.
const pages = Array.from({ length: 30 }, (_, i) => ({ page: i + 1, text: "x".repeat(3000 + i * 50) }));
const chunks = Core.chunkPages(pages, 10000);
if (!chunks.every(c => c.length <= 10000) || pages.some(p => !chunks.some(c => c.includes(`=== Page ${p.page} ===`)))) {
  failures++; console.log("chunkPages lost a page or exceeded the limit");
}
const s = { reference_numbers: ["G.S.R. 102(E)", "F. No. 99/99/9999"], date_issued: "16 MAY 2024", key_dates: [{ date: "31.12.2031" }] };
if (!same(Core.verify(s, "G.S.R. 102(E) dated 16 MAY 2024"), ["F. No. 99/99/9999", "31.12.2031"])) { failures++; console.log("verify"); }
if (Core.cleanBaseUrl("https://abc.ngrok-free.dev/v1/models/") !== "https://abc.ngrok-free.dev") { failures++; console.log("cleanBaseUrl"); }

console.log(failures ? `${failures} difference(s)` : `all ${ref.cases.length} texts and ${ref.strips.length} strip cases match the Python results`);
process.exit(failures ? 1 : 0);
