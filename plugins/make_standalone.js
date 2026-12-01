const fs = require("fs"), path = require("path");
function walk(d, out = []) {
  for (const n of fs.readdirSync(d)) {
    const p = path.join(d, n);
    if (fs.statSync(p).isDirectory()) { if (n !== "data" && n !== "__pycache__") walk(p, out); }
    else if (p.endsWith(".py")) out.push(p);
  }
  return out;
}
const FALL = {
  settings: `
except ImportError:  # 单独安装这个插件时没有 _shared，用默认值兜底
    def cfg(key, default=None):
        return default
    def need(key):
        raise RuntimeError(
            "缺少配置：请把 _shared/settings.json 放进 plugins/_shared/，"
            "或在本插件目录放一份 settings.json"
        )
`,
  judge: `
except ImportError:
    async def judge_once(event, prov, text):
        return {"need_search": False, "need_think": False, "ok": False}
`,
  usage: `
except ImportError:
    def log_usage(tag, resp):
        return None
`,
};
let n = 0;
for (const f of walk(".")) {
  let s = fs.readFileSync(f, "utf8");
  let changed = false;
  for (const [mod, fallback] of Object.entries(FALL)) {
    const re = new RegExp(`^(\\s*)from ${mod} import ([^\\n]+)$`, "m");
    const m = s.match(re);
    if (!m) continue;
    const indent = m[1];
    const names = m[2].split("#")[0].trim();
    // 已经是 try 包裹就跳过
    if (s.includes(`try:\n${indent}    from ${mod} import`)) continue;
    const block = `try:\n${indent}    from ${mod} import ${names}${fallback.split("\n").map(l => l ? indent + l : l).join("\n")}`;
    s = s.replace(m[0], block);
    changed = true;
  }
  if (changed) { fs.writeFileSync(f, s); n++; }
}
console.log("加了兜底的插件文件:", n);
