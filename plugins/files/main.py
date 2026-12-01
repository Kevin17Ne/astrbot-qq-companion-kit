import asyncio
import json
import os
import re
import shutil
import time

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
PARSED = os.path.join(DATA, "parsed")
INDEX = os.path.join(DATA, "index.json")
os.makedirs(PARSED, exist_ok=True)
HEAD_CHARS = 900          # 提示词里只放开头
EXTRACT_CAP = 300000      # 单个文件最多解析这么多字
XLSX_ROWS = 2000          # 表格解析上限（不是展示上限）
PDF_PAGES = 200


def _safe(name: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fa5.\-]", "_", name or "file")[:60]


def _index():
    try:
        return json.load(open(INDEX, encoding="utf-8"))
    except Exception:
        return []


def _save_index(items):
    json.dump(items, open(INDEX, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def read_docx(path):
    import docx
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for tb in d.tables:
        for row in tb.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                parts.append(" | ".join(cells))
    return "\n".join(parts)


def read_xlsx(path):
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets[:5]:
        out.append(f"[表：{ws.title}]")
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= XLSX_ROWS:
                out.append("…（表太长，后面省略）")
                break
            cells = [str(c) for c in row if c is not None]
            if cells:
                out.append(" | ".join(cells))
    return "\n".join(out)


def read_xls(path):
    import xlrd
    wb = xlrd.open_workbook(path)
    out = []
    for ws in wb.sheets()[:5]:
        out.append(f"[表：{ws.name}]")
        for r in range(min(ws.nrows, XLSX_ROWS)):
            cells = [str(v) for v in ws.row_values(r) if str(v).strip()]
            if cells:
                out.append(" | ".join(cells))
    return "\n".join(out)


def read_pdf(path):
    from pypdf import PdfReader
    r = PdfReader(path)
    out = []
    for page in r.pages[:PDF_PAGES]:
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        if t.strip():
            out.append(t.strip())
    return "\n".join(out)


def read_text(path):
    for enc in ("utf-8", "gbk", "utf-16"):
        try:
            return open(path, encoding=enc).read()
        except Exception:
            continue
    return ""


def extract(path, name):
    ext = os.path.splitext(name or path)[1].lower()
    try:
        if ext == ".docx":
            return read_docx(path)
        if ext in (".xlsx", ".xlsm"):
            return read_xlsx(path)
        if ext == ".xls":
            return read_xls(path)
        if ext == ".pdf":
            return read_pdf(path)
        if ext in (".txt", ".md", ".csv", ".json", ".log", ".py", ".js", ".html"):
            return read_text(path)
        if ext in (".doc", ".ppt", ".pptx"):
            return "（老格式或演示文稿，暂时读不了内容）"
    except Exception as e:
        return f"（读取失败：{str(e)[:60]}）"
    return "（这个格式我读不了）"


@register("files", "dsh", "读文件：开头给她，细节她自己翻", "2.0.0")
class Files(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def inject_file(self, event: AstrMessageEvent, request) -> None:
        try:
            blocks = []
            for comp in event.get_messages():
                if "file" not in comp.__class__.__name__.lower():
                    continue
                name = getattr(comp, "name", "") or "文件"
                try:
                    path = comp.file
                except Exception:
                    path = getattr(comp, "file_", "") or ""
                if not path or not os.path.exists(path):
                    blocks.append(f"【他发来一个文件：{name}】（我拿不到内容）")
                    continue
                target = os.path.join(PARSED, f"{int(time.time())}_{_safe(name)}")
                try:
                    shutil.copyfile(path, target)
                except Exception:
                    target = path
                text = (extract(target, name) or "").strip()[:EXTRACT_CAP]
                lines = text.splitlines() if text else []
                key = _safe(name)
                if text:
                    txt_path = os.path.join(PARSED, f"{_safe(name)}.parsed.txt")
                    open(txt_path, "w", encoding="utf-8").write(text)
                    items = [x for x in _index() if x.get("name") != key]
                    items.append({"name": key, "file": os.path.basename(txt_path),
                                  "chars": len(text), "lines": len(lines),
                                  "ts": time.time(), "display": name})
                    _save_index(items[-20:])
                    head = text[:HEAD_CHARS]
                    blocks.append(
                        f"【他发来的文件：{name}】共 {len(text)} 字、{len(lines)} 行。开头部分：\n{head}\n"
                        f"（这只是开头。要看全部，用 read_file_part；要找某个词，用 search_file）")
                    logger.info(f"[files] 解析 {name} → {len(text)} 字")
                else:
                    blocks.append(f"【他发来一个文件：{name}】（没读到文字，可能是扫描件或图片）")
            if blocks:
                request.system_prompt = (
                    (request.system_prompt or "")
                    + "\n\n" + "\n\n".join(blocks)
                    + "\n\n（这些是他发来的文件，直接当他说过的）"
                )
        except Exception as e:
            logger.info(f"[files] 处理失败: {str(e)[:60]}")

    def _find(self, name: str):
        items = _index()
        key = _safe(name or "")
        for it in reversed(items):
            if not name or key in it["name"] or it.get("display") == name:
                p = os.path.join(PARSED, it["file"])
                if os.path.exists(p):
                    return it, p
        return None, None

    @filter.llm_tool(name="read_file_part")
    async def read_file_part(self, event: AstrMessageEvent, name: str = "",
                             start: int = 0, lines: int = 120) -> str:
        """看文件的具体内容（分页）。文件开头你看过了，这里看更多。

        Args:
            name(string): 文件名，留空就用最近那个
            start(number): 从第几行开始（从 0 数）
            lines(number): 看多少行
        """
        it, p = self._find(name)
        if not p:
            return "没找到这个文件"
        try:
            all_lines = open(p, encoding="utf-8").read().splitlines()
        except Exception as e:
            return f"读不了：{str(e)[:40]}"
        s = max(0, int(start or 0))
        n = max(10, min(int(lines or 120), 400))
        chunk = all_lines[s:s + n]
        head = f"（第 {s+1}-{s+len(chunk)} 行，共 {len(all_lines)} 行）\n"
        return head + "\n".join(chunk)

    @filter.llm_tool(name="search_file")
    async def search_file(self, event: AstrMessageEvent, keyword: str,
                          name: str = "") -> str:
        """在文件里找关键词，返回出现的上下文。

        Args:
            keyword(string): 要找的词
            name(string): 文件名，留空就用最近那个
        """
        it, p = self._find(name)
        if not p:
            return "没找到这个文件"
        try:
            lines = open(p, encoding="utf-8").read().splitlines()
        except Exception as e:
            return f"读不了：{str(e)[:40]}"
        k = str(keyword or "").strip()
        if not k:
            return "要找什么？"
        hits = [i for i, l in enumerate(lines) if k in l]
        if not hits:
            return f"文件里没有「{k}」"
        out = [f"「{k}」出现 {len(hits)} 次，前几次："]
        for i in hits[:8]:
            out.append(f"  第{i+1}行：{lines[i][:100]}")
        return "\n".join(out)
