const fs = require("fs"), path = require("path");
const ROOT = ".";
const INSERT = `_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
`;
function walk(d, out = []) {
  for (const n of fs.readdirSync(d)) {
    const p = path.join(d, n);
    if (fs.statSync(p).isDirectory()) walk(p, out);
    else if (p.endsWith(".py")) out.push(p);
  }
  return out;
}
let changed = 0;
for (const f of walk(ROOT)) {
  let s = fs.readFileSync(f, "utf8");
  if (!s.includes("/root/AstrBot-master")) continue;
  // 双引号
  s = s.replace(/"\/root\/AstrBot-master([^"]*)"/g, (m, rest) => `f"{_ROOT}${rest}"`);
  // 单引号
  s = s.replace(/'\/root\/AstrBot-master([^']*)'/g, (m, rest) => `f"{_ROOT}${rest}"`);
  if (!s.includes("_ROOT =")) {
    // 插到最后一个 import 之后
    const lines = s.split("\n");
    let idx = 0;
    for (let i = 0; i < lines.length; i++) if (/^(import |from )/.test(lines[i])) idx = i;
    lines.splice(idx + 1, 0, INSERT.trimEnd());
    s = lines.join("\n");
  }
  fs.writeFileSync(f, s);
  changed++;
  console.log("改了", f);
}
console.log("共", changed, "个文件");
