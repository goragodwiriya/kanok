"""หน้า HTML แสดงไอคอนทั้งชุดเป็นตาราง — ใช้ตรวจผลการนำเข้าด้วยตา (เปิดในเบราว์เซอร์ได้เลย ไม่ต้องมีเซิร์ฟเวอร์)

วาดจาก path ในต้นฉบับโดยตรง (ไม่ผ่านฟอนต์) จึงเห็นรูปจริงที่จะถูก build
"""
from __future__ import annotations

import html

from .project import Project, fmt


def render(project: Project, highlight: set[int] = frozenset(), title: str | None = None) -> str:
    m = project.metrics
    title = title or f'{project.family} — {len(project.icons)} ไอคอน'
    cells = []
    for icon in project.icons:
        shift = project.baseline_shift(icon.grid) / m.scale
        paths = ''.join(f'<path d="{html.escape(d)}"/>' for d in icon.paths)
        names = html.escape(', '.join(icon.names))
        cls = ' class="new"' if icon.code in highlight else ''
        # เส้นฐานของฟอนต์ (เส้นประ) ช่วยดูว่าไอคอนวางระดับเดียวกับตัวอักษรหรือไม่
        base = (m.ascent / m.scale) - shift
        cells.append(
            f'<figure{cls}><svg viewBox="0 {fmt(-shift)} {fmt(icon.width)} {fmt(project.height)}">'
            f'<line x1="0" x2="{fmt(icon.width)}" y1="{fmt(base)}" y2="{fmt(base)}"/>'
            f'{paths}</svg><figcaption>{names}<br><code>\\{icon.code:x}</code></figcaption></figure>')
    return f'''<!DOCTYPE html>
<html lang="th"><head><meta charset="utf-8"><title>{html.escape(title)}</title>
<style>
body {{ font: 13px/1.4 system-ui, sans-serif; margin: 16px; background: #fafafa; color: #222; }}
h1 {{ font-size: 16px; }}
main {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(112px, 1fr)); gap: 8px; }}
figure {{ margin: 0; padding: 10px 6px; background: #fff; border: 1px solid #e3e3e3; border-radius: 6px; text-align: center; }}
figure.new {{ border-color: #1a73e8; box-shadow: 0 0 0 2px #1a73e855; }}
svg {{ height: 48px; max-width: 100%; overflow: visible; }}
svg path {{ fill: currentColor; }}
svg line {{ stroke: #e8710a; stroke-width: 1px; stroke-dasharray: 3 2; vector-effect: non-scaling-stroke; }}
figcaption {{ margin-top: 6px; word-break: break-all; }}
code {{ color: #888; }}
</style></head><body>
<h1>{html.escape(title)}</h1>
<main>
{chr(10).join(cells)}
</main></body></html>
'''

