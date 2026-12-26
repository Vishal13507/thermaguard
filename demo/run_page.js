// Runs the calculation of the finished page without a browser. node run_page.js PAGE CASES OUT [part of parts]
const fs = require("fs"), [page, cases, out, part, parts] = process.argv.slice(2);
const html = fs.readFileSync(page, "utf8"), code = html.slice(html.indexOf("// The page's calculation"), html.indexOf("const $ ="));
const simulate = new Function(code + "; return what => simulate(D, what);")();
const names = ["guard", "alarm", "fixed", "delayed", "both"], list = JSON.parse(fs.readFileSync(cases)), rows = [];
for (let i = +part || 0; i < list.length; i += +parts || 1) {
  const [board, watts, seconds, cold, air, settings] = list[i], r = simulate({board, watts, seconds, cold: !!cold, air, settings});
  rows.push([i, r.burns, ...names.map(n => r.off[n]), ...names.map(n => +r.inTime[n]), r.value("junction", Math.min(r.burns, seconds || r.end) * .999)].map(v => v === Infinity ? 1e99 : v));
}
fs.writeFileSync(out, new Float64Array(rows.flat()));
