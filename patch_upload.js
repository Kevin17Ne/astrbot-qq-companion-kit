const fs = require("fs");
let s = fs.readFileSync("tools/github_upload.js", "utf8");
const start = s.indexOf("  const blobs = [];");
const end = s.indexOf("  console.log(`✅ 完成");
if (start < 0 || end < 0) { console.log("边界没找到"); process.exit(1); }
const NEW = `  // 用 Contents API 逐个文件上传（对空仓库/普通仓库都稳）
  let ok = 0, fail = 0;
  for (const f of files) {
    try {
      const content = fs.readFileSync(f.full).toString("base64");
      await api("PUT", \`/repos/\${me.login}/\${repo}/contents/\${encodeURI(f.rel)}\`, {
        message: \`add: \${f.rel}\`,
        content,
      });
      ok++;
      if (ok % 20 === 0) console.log(\`  已上传 \${ok}/\${files.length}\`);
    } catch (e) {
      fail++;
      console.error(\`  ✗ \${f.rel}: \${e.message}\`);
    }
  }
  console.log(\`上传完成：成功 \${ok}，失败 \${fail}\`);
`;
s = s.slice(0, start) + NEW + s.slice(end);
fs.writeFileSync("tools/github_upload.js", s);
console.log("已改为逐个上传");
