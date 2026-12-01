import asyncio
import base64
import csv
import io
import json
import os
import re
import time

import aiohttp

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

ONEBOT = "http://127.0.0.1:3000"
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "data", "out")
os.makedirs(OUT, exist_ok=True)


def _safe(name: str) -> str:
    n = re.sub(r"[\\/:*?\"<>|]", "_", str(name or "file")).strip() or "file"
    return n[:60]


def _write_txt(path, content):
    open(path, "w", encoding="utf-8").write(content)


def _write_md(path, content):
    open(path, "w", encoding="utf-8").write(content)


def _write_csv(path, content):
    rows = [r for r in content.splitlines() if r.strip()]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        for line in rows:
            sep = "\t" if "\t" in line else ("," if "," in line else "|")
            w.writerow([c.strip() for c in line.split(sep)])


def _write_docx(path, content, title=""):
    import docx
    d = docx.Document()
    if title:
        d.add_heading(title, level=1)
    for line in content.splitlines():
        s = line.rstrip()
        if not s:
            d.add_paragraph("")
        elif s.startswith("## "):
            d.add_heading(s[3:], level=2)
        elif s.startswith("# "):
            d.add_heading(s[2:], level=1)
        elif s.startswith("- "):
            d.add_paragraph(s[2:], style="List Bullet")
        else:
            d.add_paragraph(s)
    d.save(path)


def _write_xlsx(path, content, title="Sheet1"):
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (title or "Sheet1")[:28]
    for line in content.splitlines():
        if not line.strip():
            continue
        sep = "\t" if "\t" in line else ("," if "," in line else "|")
        ws.append([c.strip() for c in line.split(sep)])
    for col in "ABCDEFGHIJ":
        ws.column_dimensions[col].width = 18
    wb.save(path)


def _write_pdf(path, content, title=""):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    c = canvas.Canvas(path, pagesize=A4)
    c.setFont("STSong-Light", 11)
    y = 800
    if title:
        c.setFont("STSong-Light", 15)
        c.drawString(50, y, title[:40])
        y -= 30
        c.setFont("STSong-Light", 11)
    for line in content.splitlines():
        while len(line) > 46:
            c.drawString(50, y, line[:46])
            line = line[46:]
            y -= 16
            if y < 50:
                c.showPage(); c.setFont("STSong-Light", 11); y = 800
        c.drawString(50, y, line)
        y -= 16
        if y < 50:
            c.showPage(); c.setFont("STSong-Light", 11); y = 800
    c.save()


@register("file_out", "dsh", "帮她生成文件并发给主人", "1.0.0")
class FileOut(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.llm_tool(name="make_file")
    async def make_file(self, event: AstrMessageEvent, name: str, content: str,
                        fmt: str = "txt") -> str:
        """生成一个文件。整理完内容后用它写成文件，再用 send_file 发出去。

        Args:
            name(string): 文件名（不带扩展名也行）
            content(string): 文件内容。表格类用每行一条、用 , 或 | 分隔列
            fmt(string): txt / md / csv / xlsx / docx / pdf
        """
        f = str(fmt or "txt").lower().strip(".")
        base = _safe(name)
        base = re.sub(r"\.(txt|md|csv|xlsx|docx|pdf)$", "", base, flags=re.I)
        path = os.path.join(OUT, f"{base}.{f}")
        try:
            if f in ("txt", "text"):
                _write_txt(path, str(content))
                f = "txt"
            elif f in ("md", "markdown"):
                _write_md(path, str(content))
                f = "md"
            elif f == "csv":
                _write_csv(path, str(content))
            elif f in ("xlsx", "excel"):
                _write_xlsx(path, str(content), base)
            elif f in ("docx", "word"):
                _write_docx(path, str(content), base)
            elif f == "pdf":
                _write_pdf(path, str(content), base)
            else:
                return f"不支持 {f} 格式"
        except Exception as e:
            logger.info(f"[fileout] 生成失败: {str(e)[:60]}")
            return f"生成失败：{str(e)[:40]}"
        size = os.path.getsize(path)
        logger.info(f"[fileout] 生成 {os.path.basename(path)} {size}B")
        return f"已生成 {os.path.basename(path)}（{size//1024 or 1}KB）"

    @filter.llm_tool(name="send_file")
    async def send_file(self, event: AstrMessageEvent, name: str = "") -> str:
        """把生成好的文件发给主人。make_file 之后调用。

        Args:
            name(string): 文件名，留空就发最近生成的那个
        """
        path = ""
        if name:
            cand = os.path.join(OUT, _safe(name))
            if os.path.exists(cand):
                path = cand
            else:
                for f in os.listdir(OUT):
                    if _safe(name) in f:
                        path = os.path.join(OUT, f)
                        break
        if not path:
            files = sorted((os.path.join(OUT, f) for f in os.listdir(OUT)),
                           key=os.path.getmtime, reverse=True)
            path = files[0] if files else ""
        if not path or not os.path.exists(path):
            return "没找到要发的文件"

        origin = event.unified_msg_origin or ""
        tail = origin.split(":")[-1]
        if not tail.isdigit():
            return "这里发不了文件"
        try:
            payload = {"file": path, "name": os.path.basename(path)}
            if "GroupMessage" in origin:
                ep = "upload_group_file"
                payload["group_id"] = int(tail)
            else:
                ep = "upload_private_file"
                payload["user_id"] = int(tail)
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{ONEBOT}/{ep}", json=payload,
                                  timeout=aiohttp.ClientTimeout(total=60)) as r:
                    d = await r.json()
            if str(d.get("status")) == "ok":
                logger.info(f"[fileout] 已发送 {os.path.basename(path)}")
                return f"发过去了：{os.path.basename(path)}"
            return f"发送失败：{str(d.get('message') or d)[:40]}"
        except Exception as e:
            return f"发送失败：{str(e)[:40]}"
