"""สแกนหาการใช้คลาสไอคอน (<prefix>ชื่อ) ในซอร์สโค้ด — ใช้ดูว่าไอคอนไหนไม่มีที่ใช้ และก่อนลบ/เปลี่ยนชื่อ

ข้อจำกัดที่ต้องรู้ (หน้าจอแจ้งผู้ใช้):
- หาเจอเฉพาะชื่อที่เขียนเต็ม ๆ ในไฟล์ ชื่อที่ประกอบในโค้ด ('icon-' + name) หาไม่เจอ
  ส่วนที่ประกอบครึ่งเดียว ('icon-arrow-' + dir) เก็บไว้ใน partial เพื่อบอกว่าไอคอนกลุ่มนั้นอาจถูกใช้
- ชื่อไอคอนที่เก็บในฐานข้อมูล (เช่น เมนู) ไม่อยู่ในไฟล์ — สแกนไม่เจอ
- กฎ CSS ที่กำหนดรูป (.icon-x:before) ไม่นับเป็นการใช้ ไม่อย่างนั้นทุกไอคอนจะ "ถูกใช้" จาก fonts.css
- ไฟล์ที่อ้างชื่อไอคอนต่างกันเกิน CATALOG_NAMES ชื่อ ถือเป็นหน้ารวมไอคอน (เช่น Now/css/index.html
  ซึ่งเป็น demo ของ IcoMoon มีครบ 296 ตัวในทุกโปรเจ็ค) ไม่นับเป็นการใช้ เก็บรายชื่อไว้ใน catalogs
  — ตัวเลือกไอคอน (IconPickerComponent.js อ้าง 77 ชื่อ) ยังนับ เพราะลบแล้วตัวเลือกพัง
"""
from __future__ import annotations

import collections
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

DEFAULT_EXTS = ('.php', '.js', '.mjs', '.ts', '.vue', '.html', '.htm', '.tpl', '.css', '.scss', '.json')
DEFAULT_SKIP_DIRS = ('node_modules', 'vendor', 'dist', 'cache', '__pycache__')
MAX_BYTES = 2 * 1024 * 1024
MAX_HITS = 200          # ตำแหน่งที่เก็บต่อชื่อ (นับจำนวนครบทุกครั้ง)
CATALOG_NAMES = 120     # ไฟล์ที่อ้างชื่อต่างกันเกินนี้ = หน้ารวมไอคอน


@dataclass(frozen=True)
class Hit:
    path: Path
    line: int


@dataclass
class Usage:
    prefix: str
    roots: list[Path]
    counts: collections.Counter = field(default_factory=collections.Counter)
    hits: dict[str, list[Hit]] = field(default_factory=dict)
    partial: collections.Counter = field(default_factory=collections.Counter)   # 'arrow-' จาก 'icon-arrow-' + x
    catalogs: list[Path] = field(default_factory=list)                         # หน้ารวมไอคอนที่ไม่นับ
    code_counts: collections.Counter = field(default_factory=collections.Counter)  # CSS ที่อ้าง codepoint ตรง ๆ
    code_hits: dict[int, list[Hit]] = field(default_factory=dict)
    files: int = 0
    cancelled: bool = False

    def count(self, names: list[str], code: int | None = None) -> int:
        """จำนวนที่ใช้: ชื่อคลาส + CSS ที่อ้าง codepoint ตรง ๆ (เช่น [data-theme-state=light]:before)"""
        return sum(self.counts[n] for n in names) + (self.code_counts[code] if code is not None else 0)

    def hits_for(self, names: list[str], code: int | None = None) -> list[Hit]:
        hits = [h for n in names for h in self.hits.get(n, [])]
        return hits + (self.code_hits.get(code, []) if code is not None else [])

    def maybe_dynamic(self, names: list[str]) -> list[str]:
        """ส่วนต้นของชื่อที่ถูกประกอบในโค้ด และตรงกับชื่อเหล่านี้ — ไอคอนอาจถูกใช้แม้นับได้ 0"""
        return sorted(p for p in self.partial if any(n.startswith(p) for n in names))

    def unknown(self, known: set[str]) -> list[tuple[str, int]]:
        """คลาสที่ขึ้นต้นด้วย prefix แต่ไม่มีในชุดไอคอน (อาจเป็นไอคอนที่หาย หรือคลาสอื่นที่ชื่อบังเอิญขึ้นต้นเหมือนกัน)"""
        return sorted(((n, c) for n, c in self.counts.items() if n not in known), key=lambda x: (-x[1], x[0]))

    def relative(self, path: Path) -> str:
        for root in self.roots:
            try:
                return str(path.relative_to(root))
            except ValueError:
                continue
        return str(path)


def scan(roots: list[str | Path], prefix: str, exts: tuple[str, ...] = DEFAULT_EXTS,
         skip_dirs: tuple[str, ...] = DEFAULT_SKIP_DIRS,
         progress: Callable[[int, Path], None] | None = None,
         cancel: Callable[[], bool] | None = None) -> Usage:
    """อ่านทุกไฟล์ใต้ roots (ข้ามโฟลเดอร์ที่ขึ้นต้นด้วยจุดและ skip_dirs, ไฟล์ใหญ่เกิน 2 MB)"""
    usage = Usage(prefix=prefix, roots=[Path(r) for r in roots])
    needle = prefix.encode()
    pattern = re.compile(rb'(?<![\w-])' + re.escape(needle) + rb'([A-Za-z0-9_][A-Za-z0-9_-]*)')
    skip = set(skip_dirs)
    exts = tuple(e.lower() for e in exts)
    seen: set[Path] = set()
    for root in usage.roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if d not in skip and not d.startswith('.'))
            for name in filenames:
                if not name.lower().endswith(exts):
                    continue
                path = Path(dirpath, name)
                if path in seen:
                    continue        # roots ซ้อนกัน
                seen.add(path)
                try:
                    if path.stat().st_size > MAX_BYTES:
                        continue
                    data = path.read_bytes()
                except OSError:
                    continue
                usage.files += 1
                if needle in data:
                    _scan_file(path, data, pattern, usage)
                if name.lower().endswith(('.css', '.scss')) and b'content' in data:
                    _scan_css_codes(path, data, usage, needle)
                if usage.files % 500 == 0:
                    if progress:
                        progress(usage.files, path)
                    if cancel and cancel():
                        usage.cancelled = True
                        return usage
    if progress:
        progress(usage.files, Path())
    return usage


_CSS_CODE = re.compile(rb'content\s*:\s*["\']\\([0-9a-fA-F]{4,6})["\']')
_CSS_COMMENT = re.compile(rb'/\*.*?\*/', re.S)


def _scan_css_codes(path: Path, data: bytes, usage: Usage, prefix: bytes) -> None:
    """CSS ที่ใช้ codepoint ของฟอนต์ตรง ๆ — นับเป็นการใช้ไอคอนนั้น ยกเว้นกฎที่กำหนดรูป (.icon-x:before ล้วน)"""
    definition = re.compile(rb'\.' + re.escape(prefix) + rb'[\w-]+::?before')
    for m in _CSS_CODE.finditer(data):
        code = int(m.group(1), 16)
        if not (0xE000 <= code <= 0xF8FF or 0xF0000 <= code <= 0x10FFFD):
            continue
        brace = data.rfind(b'{', 0, m.start())
        selectors = _CSS_COMMENT.sub(b'', data[data.rfind(b'}', 0, brace) + 1:brace])
        parts = [s.strip() for s in selectors.split(b',') if s.strip()]
        if parts and all(definition.fullmatch(s) for s in parts):
            continue
        usage.code_counts[code] += 1
        hits = usage.code_hits.setdefault(code, [])
        if len(hits) < MAX_HITS:
            hits.append(Hit(path, data.count(b'\n', 0, m.start()) + 1))


def _scan_file(path: Path, data: bytes, pattern: re.Pattern, usage: Usage) -> None:
    line, pos = 1, 0
    found: dict[str, list[int]] = {}
    partial = collections.Counter()
    for m in pattern.finditer(data):
        rest = data[m.end():m.end() + 10]
        if rest.startswith(b':before') or rest.startswith(b'::before'):
            continue        # กฎที่กำหนดรูป ไม่ใช่การใช้
        raw = m.group(1).decode('ascii')
        if raw.endswith(('-', '_')):
            partial[raw] += 1
            continue
        line += data.count(b'\n', pos, m.start())
        pos = m.start()
        found.setdefault(raw, []).append(line)
    if len(found) > CATALOG_NAMES:
        usage.catalogs.append(path)
        return
    usage.partial.update(partial)
    for name, lines in found.items():
        usage.counts[name] += len(lines)
        hits = usage.hits.setdefault(name, [])
        hits.extend(Hit(path, n) for n in lines[:MAX_HITS - len(hits)])
