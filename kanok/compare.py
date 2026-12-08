"""เปรียบเทียบรูปไอคอนสองรูป — ขนาดเท่ากันไหม ตำแหน่งตรงกันไหม ซ้อนทับกันพอดีไหม

พิกัดที่เทียบคือ "พิกัดในฟอนต์" (แกน y ชี้ลง สูง 1024 ตามกรอบ em): ไอคอนในชุดเลื่อนตามเส้นฐานของ grid แล้ว
(ตรงกับที่ฟอนต์วาดจริง) — ไอคอนที่นำเข้าจากฟอนต์อยู่ในพิกัดนี้อยู่แล้ว จึงเทียบชุดกับฟอนต์ที่ build แล้วได้ตรง
พื้นที่คิดหลังรวมเส้นที่ซ้อนกัน (skia-pathops simplify) — รูนับเป็นที่ว่าง
ส่วนที่ทับกันวัดจากภาพระดับเทาแบบลบรอยหยัก (QImage ไม่ต้องมีหน้าต่าง) ด้วยค่าความเข้มที่ซ้อนกัน (ผลรวม min/max)
ไม่ใช้ boolean ของเส้น: รูปที่เกือบเหมือนกันมีขอบซ้อนกันพอดี ซึ่ง pathops.op คำนวณผิด
(ทดสอบจริง 2026-12-08: unzip เทียบกับตัวเองในฟอนต์ได้ 39%, เลื่อนรูปนิดหน่อยก่อนก็ยังผิด 89 จาก 296 คู่)
และภาพขาวดำทำให้ไอคอนเส้นบางคลาดเคลื่อนหลายเปอร์เซ็นต์จากเศษปัดพิกัด
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

from fontTools.pens.areaPen import AreaPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path

from .project import Icon, Project, fmt

SIZE_TOLERANCE = 0.01       # ขนาดต่างไม่เกิน 1% ของด้าน (อย่างน้อย 2 หน่วย) = เท่ากัน
POSITION_TOLERANCE = 4.0    # กึ่งกลางห่างไม่เกิน 4 หน่วย (จาก 1024) = ตรงกัน
OVERLAP_GOOD = 0.98         # ทับกันอย่างน้อย 98% ของพื้นที่รวม = ซ้อนทับพอดี


@dataclass
class Shape:
    label: str
    paths: list[str]
    width: float
    code: int | None = None
    names: list[str] = field(default_factory=list)
    shift: float = 0.0          # ที่เลื่อนจากพิกัดไอคอนมาเป็นพิกัดในฟอนต์ (ใช้แปลงกลับตอนปรับรูป)


def transformed(paths: list[str], m: tuple[float, float, float, float, float, float]) -> list[str]:
    out = []
    for d in paths:
        pen = SVGPathPen(None, ntos=fmt)
        parse_path(d, TransformPen(pen, m))
        out.append(pen.getCommands())
    return [d for d in out if d]


def from_icon(project: Project, icon: Icon) -> Shape:
    shift = project.baseline_shift(icon.grid) / project.metrics.scale
    paths = transformed(icon.paths, (1, 0, 0, 1, 0, shift)) if shift else list(icon.paths)
    return Shape(label=f'{project.prefix}{icon.name}', paths=paths, width=icon.width, code=icon.code,
                 names=icon.names, shift=shift)


def from_project(project: Project) -> list[Shape]:
    return [from_icon(project, i) for i in project.icons]


def sibling_css(font: Path) -> list[Path]:
    """CSS ที่มากับฟอนต์ (โฟลเดอร์เดียวกันหรือโฟลเดอร์แม่ ที่อ้างชื่อไฟล์ฟอนต์) — ใช้ตั้งชื่อรูปตามคลาส
    เช่น Now/css/fonts/icomoon.ttf ↔ Now/css/fonts.css, ชุดจาก IcoMoon: fonts/icomoon.ttf ↔ style.css"""
    found = []
    for folder in (font.parent, font.parent.parent):
        for css_file in sorted(folder.glob('*.css')):
            try:
                if css_file.stat().st_size < 2_000_000 and font.stem in css_file.read_text(encoding='utf-8',
                                                                                            errors='replace'):
                    found.append(css_file)
            except OSError:
                continue
    return found


def load_shapes(path: str | Path, height: float = 1024) -> list[Shape]:
    """รูปจากไฟล์: selection.json (เลื่อนตามเส้นฐานของชุดนั้น), ฟอนต์ (ชื่อจาก CSS ข้าง ๆ ถ้ามี), SVG, โฟลเดอร์, zip, ภาพ"""
    path = Path(path)
    if path.suffix.lower() == '.json':
        return from_project(Project.load(path))
    from .importer import FONT_SUFFIXES, import_sources
    names_css = sibling_css(path) if path.suffix.lower() in FONT_SUFFIXES else []
    result = import_sources([path], height, names_css=names_css)
    if not result.icons and result.errors:
        raise ValueError(result.errors[0])
    return [Shape(label=i.name, paths=i.paths, width=i.width, code=i.code, names=[i.name, *i.aliases])
            for i in result.icons]


def _skia(shape: Shape):
    import pathops
    p = pathops.Path()
    pen = p.getPen()
    for d in shape.paths:
        parse_path(d, pen)
    p.simplify(fix_winding=True)
    return p


def _area(path) -> float:
    pen = AreaPen(None)
    path.draw(pen)
    return abs(pen.value)


def signed(value: float) -> str:
    """จำนวนเต็มมีเครื่องหมาย ไม่แสดง -0 (ค่าเล็ก ๆ ที่ปัดแล้วเป็นศูนย์)"""
    n = round(value)
    return f'{n:+d}' if n else '0'


@dataclass
class Metrics:
    a_box: tuple | None
    b_box: tuple | None
    a_area: float               # พื้นที่จริง (หน่วย²) หลังรวมเส้นซ้อน
    b_area: float
    iou: float                  # ส่วนที่ทับกัน ÷ พื้นที่รวม (0–1)
    cover_a: float              # ส่วนของ A ที่ B ทับ
    cover_b: float
    a_width: float
    b_width: float

    @staticmethod
    def _size(box) -> tuple[float, float]:
        return (box[2] - box[0], box[3] - box[1]) if box else (0.0, 0.0)

    @staticmethod
    def _center(box) -> tuple[float, float]:
        return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2) if box else (0.0, 0.0)

    @property
    def a_size(self):
        return self._size(self.a_box)

    @property
    def b_size(self):
        return self._size(self.b_box)

    @property
    def size_delta(self) -> tuple[float, float]:
        (aw, ah), (bw, bh) = self.a_size, self.b_size
        return bw - aw, bh - ah

    @property
    def offset(self) -> tuple[float, float]:
        (ax, ay), (bx, by) = self._center(self.a_box), self._center(self.b_box)
        return bx - ax, by - ay

    @property
    def weight_ratio(self) -> float:
        """น้ำหนักภาพ (พื้นที่หมึก) B ÷ A"""
        return self.b_area / self.a_area if self.a_area > 0 else 0.0

    @property
    def same_size(self) -> bool:
        (aw, ah), (bw, bh) = self.a_size, self.b_size
        tol = lambda v: max(2.0, v * SIZE_TOLERANCE)  # noqa: E731
        return abs(aw - bw) <= tol(bw) and abs(ah - bh) <= tol(bh)

    @property
    def same_position(self) -> bool:
        dx, dy = self.offset
        return abs(dx) <= POSITION_TOLERANCE and abs(dy) <= POSITION_TOLERANCE

    @property
    def fits(self) -> bool:
        return self.iou >= OVERLAP_GOOD

    def summary(self) -> list[tuple[bool, str]]:
        (aw, ah), (bw, bh) = self.a_size, self.b_size
        dw, dh = self.size_delta
        dx, dy = self.offset
        return [
            (self.same_size, f'ขนาด: A {aw:.0f}×{ah:.0f} · B {bw:.0f}×{bh:.0f} (ต่าง {signed(dw)}, {signed(dh)})'),
            (self.same_position, f'ตำแหน่งกึ่งกลาง: B อยู่ห่างจาก A {signed(dx)}, {signed(dy)} หน่วย'),
            (self.fits, f'ซ้อนทับกัน {self.iou:.1%} ของพื้นที่รวม (ทับ A {self.cover_a:.0%} · ทับ B {self.cover_b:.0%})'),
            (abs(self.weight_ratio - 1) <= 0.05, f'น้ำหนักภาพ (พื้นที่หมึก) B = {self.weight_ratio:.0%} ของ A'),
            (abs(self.a_width - self.b_width) < 1, f'ความกว้างตัวอักษร: A {self.a_width:g} · B {self.b_width:g}'),
        ]


def _coverage(shape: Shape, box, unit: float):
    """ภาพระดับเทา (ความเข้ม = ส่วนของพิกเซลที่รูปคลุม) — เติมแบบ nonzero เหมือนฟอนต์"""
    from fontTools.pens.qtPen import QtPen
    from PIL import Image
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QTransform
    x0, y0, x1, y1 = box
    w, h = int((x1 - x0) / unit) + 3, int((y1 - y0) / unit) + 3
    img = QImage(w, h, QImage.Format.Format_Grayscale8)
    img.fill(0)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    pen = QtPen(None, path)
    for d in shape.paths:
        parse_path(d, pen)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setTransform(QTransform(1 / unit, 0, 0, 1 / unit, 1 - x0 / unit, 1 - y0 / unit))
    painter.fillPath(path, QColor(255, 255, 255))
    painter.end()
    return Image.frombuffer('L', (w, h), bytes(img.constBits()), 'raw', 'L', img.bytesPerLine(), 1)


def _total(img) -> int:
    return sum(i * c for i, c in enumerate(img.histogram()))


def measure(a: Shape, b: Shape, unit: float = 1.0) -> Metrics:
    """unit = หน่วยต่อพิกเซลของภาพที่ใช้วัดการทับกัน (1 = ละเอียด, 2 = เร็วขึ้นสี่เท่า ใช้กับการเทียบทั้งชุด)"""
    from PIL import ImageChops
    pa, pb = _skia(a), _skia(b)
    box = lambda p: tuple(p.bounds) if _area(p) > 0 else None  # noqa: E731
    ba, bb = box(pa), box(pb)
    iou = cover_a = cover_b = 0.0
    if ba and bb:
        whole = (min(ba[0], bb[0]), min(ba[1], bb[1]), max(ba[2], bb[2]), max(ba[3], bb[3]))
        ca, cb = _coverage(a, whole, unit), _coverage(b, whole, unit)
        sa, sb = _total(ca), _total(cb)
        inter, union = _total(ImageChops.darker(ca, cb)), _total(ImageChops.lighter(ca, cb))
        iou = inter / union if union else 0.0
        cover_a, cover_b = (inter / sa if sa else 0.0), (inter / sb if sb else 0.0)
    elif not ba and not bb:
        iou = 1.0
    return Metrics(a_box=ba, b_box=bb, a_area=_area(pa), b_area=_area(pb), iou=iou, cover_a=cover_a,
                   cover_b=cover_b, a_width=a.width, b_width=b.width)


def fit(a: Shape, b: Shape, mode: str = 'both', keep_aspect: bool = True) -> Shape:
    """ย่อขยาย/ย้าย A ให้กรอบรูปตรงกับ B — mode: both | size | position
    keep_aspect: ย่อขยายเท่ากันทั้งสองแกน (ไม่บิดรูป) โดยให้ด้านที่ยาวกว่าเท่ากับ B"""
    m = measure(a, b)
    if m.a_box is None or m.b_box is None:
        raise ValueError('รูปว่าง เทียบไม่ได้')
    (aw, ah), (bw, bh) = m.a_size, m.b_size
    sx, sy = (bw / aw if aw else 1.0), (bh / ah if ah else 1.0)
    if keep_aspect:
        sx = sy = min(sx, sy)
    if mode == 'position':
        sx = sy = 1.0
    (acx, acy), (bcx, bcy) = m._center(m.a_box), m._center(m.b_box)
    tx, ty = (bcx, bcy) if mode != 'size' else (acx, acy)
    # ย่อขยายรอบกึ่งกลางของ A แล้ววางกึ่งกลางที่ (tx, ty)
    matrix = (sx, 0, 0, sy, tx - acx * sx, ty - acy * sy)
    return replace(a, paths=transformed(a.paths, matrix))


def center_offset(box, width: float, height: float) -> tuple[float, float]:
    """กึ่งกลางกรอบรูปห่างจากกึ่งกลางกรอบตัวอักษร (กว้าง = ความกว้างตัวอักษร สูง = ความสูงของชุด) เท่าไร
    บวก = อยู่ทางขวา/ต่ำกว่ากึ่งกลาง (แกน y ชี้ลง)"""
    cx, cy = Metrics._center(box)
    return cx - width / 2, cy - height / 2


def is_centered(offset: tuple[float, float]) -> bool:
    return abs(offset[0]) <= POSITION_TOLERANCE and abs(offset[1]) <= POSITION_TOLERANCE


def center(shape: Shape, height: float, axes: str = 'both') -> Shape:
    """ย้ายรูปให้กึ่งกลางกรอบรูปอยู่ที่กึ่งกลางกรอบตัวอักษร — axes: both | x (แนวนอน) | y (แนวตั้ง)"""
    path = _skia(shape)
    if _area(path) <= 0:
        raise ValueError('รูปว่าง จัดกึ่งกลางไม่ได้')
    dx, dy = center_offset(tuple(path.bounds), shape.width, height)
    tx = -dx if axes in ('both', 'x') else 0.0
    ty = -dy if axes in ('both', 'y') else 0.0
    return replace(shape, paths=transformed(shape.paths, (1, 0, 0, 1, tx, ty)))


def to_icon_paths(shape: Shape) -> list[str]:
    """แปลงกลับจากพิกัดในฟอนต์เป็นพิกัดไอคอน (ย้อนการเลื่อนตามเส้นฐาน)"""
    return transformed(shape.paths, (1, 0, 0, 1, 0, -shape.shift)) if shape.shift else list(shape.paths)


def pair(a_list: list[Shape], b_list: list[Shape], by: str = 'code') -> list[tuple[Shape, Shape]]:
    """จับคู่รูปสองชุดด้วย codepoint หรือชื่อ (ชื่อใดชื่อหนึ่งตรงกันก็นับ)"""
    if by == 'code':
        index = {s.code: s for s in b_list if s.code is not None}
        return [(a, index[a.code]) for a in a_list if a.code in index]
    index = {n: s for s in b_list for n in s.names}
    out = []
    for a in a_list:
        match = next((index[n] for n in a.names if n in index), None)
        if match is not None:
            out.append((a, match))
    return out


def compare_sets(a_list: list[Shape], b_list: list[Shape], by: str = 'code',
                 progress=None) -> list[tuple[Shape, Shape, Metrics]]:
    """ทุกคู่ เรียงจากซ้อนทับกันน้อยสุด (ต่างมากสุดขึ้นก่อน) — วัดที่ 2 หน่วยต่อพิกเซลให้เร็วพอสำหรับทั้งชุด"""
    pairs = pair(a_list, b_list, by)
    rows = []
    for i, (a, b) in enumerate(pairs):
        rows.append((a, b, measure(a, b, unit=2.0)))
        if progress and i % 10 == 0:
            progress(i + 1, len(pairs))
    return sorted(rows, key=lambda r: (r[2].iou, r[0].label))
