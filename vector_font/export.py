"""ส่งออกไอคอนทีละตัวเป็น SVG PNG ICO

กรอบ: "ไอคอน" = พิกัดไอคอน 0 0 กว้าง × สูง (แบบที่ IcoMoon ส่งออก ทุกตัวขนาดเท่ากัน วางตำแหน่งตามที่ออกแบบ)
หรือ "ตัดพอดีรูป" = กรอบของตัวรูปเอง · เว้นขอบได้เป็นสัดส่วนของกรอบ
PNG/ICO เป็นภาพจัตุรัส (ไอคอนกว้างไม่เท่าสูงวางกลาง) · ICO วาดแยกทุกขนาดแล้วรวมไฟล์เดียว (คมกว่าย่อจากภาพใหญ่)
ใช้ QImage วาด ไม่ต้องเปิดหน้าต่าง — ใช้จากคำสั่ง vector-font export ได้
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path

from .project import Icon, Project, fmt

PNG_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
NAME_STYLES = {'class': 'ชื่อคลาส (icon-home)', 'name': 'ชื่อ (home)', 'code': 'codepoint (e900)'}


@dataclass
class ExportOptions:
    svg: bool = True
    png_sizes: list[int] = field(default_factory=lambda: [64])    # ว่าง = ไม่ส่งออก PNG
    ico_sizes: list[int] = field(default_factory=list)            # ว่าง = ไม่ส่งออก ICO
    color: str = '#000000'
    background: str | None = None       # None = โปร่งใส
    padding: float = 0.0                # สัดส่วนของด้านยาวของกรอบ ต่อข้าง (0–0.25)
    crop: bool = False                  # ตัดพอดีรูป
    names: str = 'class'                # class | name | code

    def formats(self) -> list[str]:
        return [f for f, on in (('svg', self.svg), ('png', self.png_sizes), ('ico', self.ico_sizes)) if on]


def frame(project: Project, icon: Icon, opts: ExportOptions) -> tuple[float, float, float, float]:
    """(x, y, กว้าง, สูง) ในพิกัดไอคอน รวมขอบที่เว้นแล้ว"""
    x, y, w, h = 0.0, 0.0, float(icon.width), float(project.height)
    if opts.crop:
        pen = BoundsPen(None)
        for d in icon.paths:
            parse_path(d, pen)
        if pen.bounds:
            x0, y0, x1, y1 = pen.bounds
            x, y, w, h = x0, y0, max(x1 - x0, 1.0), max(y1 - y0, 1.0)
    pad = max(w, h) * max(0.0, min(opts.padding, 0.45))
    return x - pad, y - pad, w + 2 * pad, h + 2 * pad


def svg_text(project: Project, icon: Icon, opts: ExportOptions) -> str:
    x, y, w, h = frame(project, icon, opts)
    name = escape(f'{project.prefix}{icon.name}')
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{fmt(x)} {fmt(y)} {fmt(w)} {fmt(h)}">',
             f'<title>{name}</title>']
    if opts.background:
        parts.append(f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
                     f'fill="{escape(opts.background)}"/>')
    parts += [f'<path d="{escape(d)}" fill="{escape(opts.color)}"/>' for d in icon.paths]
    parts.append('</svg>')
    return '\n'.join(parts) + '\n'


def render(project: Project, icon: Icon, size: int, opts: ExportOptions):
    """QImage size×size (ARGB) — รูปลบรอยหยัก วางกลาง"""
    from fontTools.pens.qtPen import QtPen
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath
    img = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(QColor(opts.background) if opts.background else QColor(0, 0, 0, 0))
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    pen = QtPen(None, path)
    for d in icon.paths:
        parse_path(d, pen)
    x, y, w, h = frame(project, icon, opts)
    s = size / max(w, h)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate((size - w * s) / 2, (size - h * s) / 2)
    p.scale(s, s)
    p.translate(-x, -y)
    p.fillPath(path, QColor(opts.color))
    p.end()
    return img


def png_bytes(project: Project, icon: Icon, size: int, opts: ExportOptions) -> bytes:
    return _png(render(project, icon, size, opts))


def _png(img) -> bytes:
    buf = io.BytesIO()
    _pil(img).save(buf, 'PNG', optimize=True)
    return buf.getvalue()


def _pil(img):
    from PIL import Image
    from PySide6.QtGui import QImage
    rgba = img.convertToFormat(QImage.Format.Format_RGBA8888)
    return Image.frombuffer('RGBA', (rgba.width(), rgba.height()), bytes(rgba.constBits()), 'raw', 'RGBA',
                            rgba.bytesPerLine(), 1).copy()


def ico_bytes(project: Project, icon: Icon, sizes: list[int], opts: ExportOptions) -> bytes:
    """ICO หลายขนาดในไฟล์เดียว — วาดแยกทุกขนาด (Pillow จะย่อจากภาพใหญ่ถ้าไม่ให้ภาพแต่ละขนาด)"""
    sizes = sorted({s for s in sizes if 0 < s <= 256}, reverse=True)
    if not sizes:
        raise ValueError('ICO ต้องมีอย่างน้อยหนึ่งขนาด (ไม่เกิน 256)')
    images = [_pil(render(project, icon, s, opts)) for s in sizes]
    buf = io.BytesIO()
    images[0].save(buf, 'ICO', sizes=[(s, s) for s in sizes], append_images=images[1:])
    return buf.getvalue()


def file_stem(project: Project, icon: Icon, style: str) -> str:
    if style == 'code':
        return f'{icon.code:x}'
    return icon.name if style == 'name' else f'{project.prefix}{icon.name}'


def planned(project: Project, icons: list[Icon], folder: Path, opts: ExportOptions) -> list[tuple[Path, Icon, str, int]]:
    """ไฟล์ที่จะเขียน (path, ไอคอน, ชนิด, ขนาด) — PNG ขนาดเดียวไม่ต่อท้ายขนาดในชื่อ"""
    out = []
    for icon in icons:
        stem = file_stem(project, icon, opts.names)
        if opts.svg:
            out.append((folder / f'{stem}.svg', icon, 'svg', 0))
        for size in opts.png_sizes:
            name = f'{stem}.png' if len(opts.png_sizes) == 1 else f'{stem}-{size}.png'
            out.append((folder / name, icon, 'png', size))
        if opts.ico_sizes:
            out.append((folder / f'{stem}.ico', icon, 'ico', 0))
    return out


def export_icons(project: Project, icons: list[Icon], folder: str | Path, opts: ExportOptions,
                 progress=None) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    files = planned(project, icons, folder, opts)
    written = []
    for i, (path, icon, kind, size) in enumerate(files):
        if kind == 'svg':
            path.write_text(svg_text(project, icon, opts), encoding='utf-8')
        elif kind == 'png':
            path.write_bytes(_png(render(project, icon, size, opts)))
        else:
            path.write_bytes(ico_bytes(project, icon, opts.ico_sizes, opts))
        written.append(path)
        if progress:
            progress(i + 1, len(files))
    return written
