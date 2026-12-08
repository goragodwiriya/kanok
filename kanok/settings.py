"""ค่าตั้งของแต่ละชุดไอคอน (เก็บใน QSettings แยกตาม path ของ selection.json)

ค่าเริ่มต้นเดาจากตำแหน่งไฟล์: ถ้า selection.json อยู่คู่กับ fonts/<ชื่อ>.ttf และ fonts.css (แบบ Now/css)
จะใช้เป็นตัวเทียบตอนตรวจ และสแกนทั้งโฟลเดอร์ now.js ถ้าไฟล์อยู่ใต้ now.js
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import css, paths
from .build import file_stem
from .project import Project
from .scanner import DEFAULT_SKIP_DIRS

DATA_DIR = paths.data_dir()


@dataclass
class ProjectSettings:
    output_dir: str = ''
    font_url: str = 'fonts/'
    ref_font: str = ''
    ref_css: str = ''
    demo_html: str = ''         # หน้าตัวอย่างไอคอนที่ deploy เขียน ('' = index.html ข้าง CSS)
    uses_css: list[str] = field(default_factory=list)
    scan_roots: list[str] = field(default_factory=list)
    skip_dirs: list[str] = field(default_factory=lambda: list(DEFAULT_SKIP_DIRS))


def defaults(path: Path | None, project: Project) -> ProjectSettings:
    stem = file_stem(project)
    s = ProjectSettings(output_dir=str(DATA_DIR / 'output' / stem))
    if path is None:
        return s
    folder = path.resolve().parent
    font = folder / 'fonts' / f'{stem}.ttf'
    if font.is_file():
        s.ref_font = str(font)
    for name in ('fonts.css', f'{stem}.css'):
        if (folder / name).is_file():
            s.ref_css = str(folder / name)
            break
    for other in sorted(folder.glob('*.css')):
        if str(other) == s.ref_css:
            continue
        try:
            if css.pua_codes(other.read_text(encoding='utf-8', errors='replace')):
                s.uses_css.append(str(other))
        except OSError:
            continue
    root = next((p for p in folder.parents if p.name == 'now.js'), None)
    s.scan_roots = [str(root or folder)]
    return s


def _key(path: Path) -> str:
    return 'projects/' + hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:16]


def load(qs, path: Path | None, project: Project) -> ProjectSettings:
    if path is None:
        return defaults(None, project)
    raw = qs.value(_key(path))
    if not raw:
        return defaults(path, project)
    try:
        data = json.loads(raw)
        base = asdict(defaults(path, project))
        base.update({k: v for k, v in data.items() if k in base})
        return ProjectSettings(**base)
    except (ValueError, TypeError):
        return defaults(path, project)


def save(qs, path: Path, settings: ProjectSettings) -> None:
    qs.setValue(_key(path), json.dumps(asdict(settings), ensure_ascii=False))
