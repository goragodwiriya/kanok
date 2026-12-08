"""นำฟอนต์ไปใช้กับโปรเจ็ค — ขั้นตอนแยกจาก build และต้องยืนยันเสมอ

ทำตามลำดับ และไม่เขียนอะไรเลยถ้าขั้นใดไม่ผ่าน:
1. build จากต้นฉบับ (selection.json)
2. ตรวจเทียบกับฟอนต์ที่โปรเจ็คใช้อยู่ (<fonts>/<ชื่อ>.ttf) — มี error = หยุด
   ไอคอนที่แก้รูปตั้งใจ (vectorFont.edited) และ codepoint ใหม่ ไม่นับเป็น error
3. เขียน <fonts>/<ชื่อ>.woff2 + .ttf และแทนช่วง BEGIN/END ใน CSS ของโปรเจ็ค (นอกช่วงคือกฎที่เขียนมือ ไม่แตะ)

ไฟล์ฟอนต์รุ่นเก่า (.eot .svg .woff) ไม่ลบ — CSS รุ่นเก่าที่เบราว์เซอร์ยังแคชไว้อาจยังเรียกอยู่
ระวัง: โฟลเดอร์ของเว็บที่มี sftp watcher จะอัปโหลดไฟล์ที่เขียนขึ้นเว็บจริงทันที
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import build, css
from .project import Project
from .verify import Report, verify


@dataclass
class Plan:
    files: dict[Path, bytes] = field(default_factory=dict)      # path → เนื้อหาใหม่
    unchanged: list[Path] = field(default_factory=list)
    report: Report | None = None
    version: str = ''

    @property
    def ok(self) -> bool:
        return self.report is None or self.report.ok

    def describe(self) -> str:
        lines = [f'{"เขียน" if p.exists() else "สร้าง"} {p}  ({len(data):,} ไบต์)' for p, data in self.files.items()]
        lines += [f'ไม่เปลี่ยน {p}' for p in self.unchanged]
        lines.append(f'version (cache-bust): {self.version}')
        return '\n'.join(lines)


def plan(project: Project, css_path: str | Path, fonts_dir: str | Path | None = None, font_url: str = 'fonts/',
         uses_css: list[str | Path] = ()) -> Plan:
    css_path = Path(css_path)
    fonts_dir = Path(fonts_dir) if fonts_dir else css_path.parent / 'fonts'
    stem = build.file_stem(project)
    result = build.build(project, font_url)
    current = fonts_dir / f'{stem}.ttf'
    report = verify(project, result.ttf, current, css_path, uses_css) if current.is_file() else None
    new_css = css.replace_block(css_path.read_text(encoding='utf-8'), project, result.version, font_url)
    out = Plan(report=report, version=result.version)
    for path, data in ((fonts_dir / f'{stem}.woff2', result.woff2), (fonts_dir / f'{stem}.ttf', result.ttf),
                       (css_path, new_css.encode('utf-8'))):
        if path.is_file() and path.read_bytes() == data:
            out.unchanged.append(path)
        else:
            out.files[path] = data
    return out


def apply(p: Plan, force: bool = False) -> list[Path]:
    if not p.ok and not force:
        raise ValueError('ตรวจเทียบไม่ผ่าน — ไม่เขียนไฟล์ (ดูรายงาน)')
    written = []
    for path, data in p.files.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f'.{path.name}.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, path)
        written.append(path)
    return written
