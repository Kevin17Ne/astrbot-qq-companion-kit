const fs = require("fs"), path = require("path");
function walk(d, out = []) {
  for (const n of fs.readdirSync(d)) {
    const p = path.join(d, n);
    if (fs.statSync(p).isDirectory()) { if (n !== "data" && n !== "__pycache__") walk(p, out); }
    else if (p.endsWith(".py")) out.push(p);
  }
  return out;
}
const ROOT_LINE = '_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))';

for (const f of walk(".")) {
  let lines = fs.readFileSync(f, "utf8").split("\n");
  let changed = false;

  // 1) 修 double try
  for (let i = 0; i < lines.length - 1; i++) {
    if (lines[i].trim() === "try:" && lines[i + 1].trim() === "try:") {
      // 找到 from X import Y as Z
      let j = i + 2, mod = null, name = null, alias = null;
      const m = lines[j] && lines[j].match(/from\s+(\w+)\s+import\s+([\w,\s]+?)(?:\s+as\s+(\w+))?\s*$/);
      if (!m) continue;
      mod = m[1]; name = m[2].trim(); alias = m[3] || name.split(",")[0].trim();
      // 找到结尾 except Exception: + ALIAS = None
      let k = j;
      for (; k < lines.length; k++) {
        if (/except Exception:/.test(lines[k]) && k + 1 < lines.length && lines[k + 1].trim() === `${alias} = None`) break;
      }
      if (k >= lines.length) continue;
      const block = [
        "try:",
        `    from ${mod} import ${name}${m[3] ? " as " + alias : ""}`,
        "except Exception:",
        `    ${alias} = None`,
      ];
      lines.splice(i, k + 2 - i, ...block);
      changed = true;
      i += block.length - 1;
    }
  }

  // 2) _ROOT 定义提前到文件头（放在 import os 之后）
  let text = lines.join("\n");
  if (text.includes("_ROOT")) {
    // 删掉旧的 _ROOT 定义
    lines = lines.filter(l => !l.startsWith("_ROOT = "));
    // 找第一处 import os
    let idx = lines.findIndex(l => /^import os\b/.test(l));
    if (idx < 0) {
      lines.unshift("import os", ROOT_LINE);
    } else {
      lines.splice(idx + 1, 0, ROOT_LINE);
    }
    changed = true;
  }

  if (changed) {
    fs.writeFileSync(f, lines.join("\n"));
    console.log("修", f);
  }
}
