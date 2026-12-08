"""โครงสร้างเส้นของไอคอนสำหรับตัวแก้รูป (ไม่ขึ้นกับ Qt)

รูปหนึ่งรูป = หลาย contour · contour = รายการจุด (Node) ที่มี handle เข้า/ออกแบบ cubic bezier
พิกัดเป็นพิกัดไอคอน (แกน y ชี้ลง สูง = height ของชุด) แบบเดียวกับ path ใน selection.json

- อ่าน path: โค้ง quadratic และ arc แปลงเป็น cubic, contour ที่มีจุดเดียว (ไม่มีพื้นที่) ตัดทิ้ง
- เขียน path: ทุก contour ต่อกันใน path เดียว ตัวเลขทศนิยมไม่เกิน 3 ตำแหน่ง
- การเติมสีเป็นแบบ nonzero เหมือนในฟอนต์ — รูเกิดจาก contour ที่วนทิศตรงข้าม (กลับทิศได้ด้วย reverse)
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field

from fontTools.pens.basePen import decomposeQuadraticSegment, decomposeSuperBezierSegment
from fontTools.pens.boundsPen import BoundsPen
from fontTools.svgLib.path import parse_path

from .project import fmt

Point = tuple[float, float]
Ref = tuple[int, int]               # (ลำดับ contour, ลำดับจุด)
KAPPA = 0.5522847498                # handle ของวงกลมจาก cubic 4 ช่วง
SMOOTH_TOLERANCE = math.radians(2)  # handle สองข้างเบนจากเส้นตรงไม่เกินนี้ = จุดโค้งต่อเนื่อง


@dataclass
class Node:
    x: float
    y: float
    cin: Point | None = None        # handle ฝั่งก่อนถึงจุดนี้
    cout: Point | None = None       # handle ฝั่งออกจากจุดนี้
    smooth: bool = False            # ลาก handle ข้างหนึ่ง อีกข้างหมุนตามให้เป็นเส้นตรง

    @property
    def pos(self) -> Point:
        return (self.x, self.y)

    def move(self, dx: float, dy: float) -> None:
        self.x += dx
        self.y += dy
        if self.cin:
            self.cin = (self.cin[0] + dx, self.cin[1] + dy)
        if self.cout:
            self.cout = (self.cout[0] + dx, self.cout[1] + dy)


@dataclass
class Contour:
    nodes: list[Node] = field(default_factory=list)
    closed: bool = True

    def segments(self):
        """(i, j) ของทุกช่วง — contour ปิดมีช่วงจากจุดสุดท้ายกลับจุดแรกด้วย"""
        n = len(self.nodes)
        for i in range(n if self.closed else n - 1):
            yield i, (i + 1) % n


def _near(a: Point, b: Point) -> bool:
    """ตำแหน่งเดียวกันเมื่อเขียนลงไฟล์ (ทศนิยม 3 ตำแหน่ง) — เทียบค่าที่ปัดแล้ว ไม่ใช่ระยะ
    เพื่อให้อ่าน-เขียนซ้ำได้ผลเดิม (ระยะแบบมีเกณฑ์มีกรณีก้ำกึ่งที่ตัดสินต่างกันก่อนและหลังปัด)"""
    return fmt(a[0]) == fmt(b[0]) and fmt(a[1]) == fmt(b[1])


def _is_smooth(node: Node) -> bool:
    if node.cin is None or node.cout is None:
        return False
    ax, ay = node.x - node.cin[0], node.y - node.cin[1]
    bx, by = node.cout[0] - node.x, node.cout[1] - node.y
    la, lb = math.hypot(ax, ay), math.hypot(bx, by)
    if la < 1e-9 or lb < 1e-9:
        return False
    cos = (ax * bx + ay * by) / (la * lb)
    return cos > math.cos(SMOOTH_TOLERANCE)


class _Builder:
    """pen ที่เก็บเส้นเป็น Contour/Node (รับจาก parse_path, pathops, glyph set ของฟอนต์)"""

    def __init__(self):
        self.contours: list[Contour] = []
        self.cur: Contour | None = None

    def moveTo(self, p):
        self.cur = Contour([Node(float(p[0]), float(p[1]))], closed=False)
        self.contours.append(self.cur)

    def lineTo(self, p):
        self.cur.nodes.append(Node(float(p[0]), float(p[1])))

    def _cubic(self, c1, c2, p):
        self.cur.nodes[-1].cout = (float(c1[0]), float(c1[1]))
        self.cur.nodes.append(Node(float(p[0]), float(p[1]), cin=(float(c2[0]), float(c2[1]))))

    def curveTo(self, *pts):
        segments = [pts] if len(pts) == 3 else decomposeSuperBezierSegment(pts)
        for c1, c2, p in segments:
            self._cubic(c1, c2, p)

    def qCurveTo(self, *pts):
        if pts[-1] is None:
            raise ValueError('ไม่รองรับ contour ที่มีแต่จุดควบคุม')
        for q, p in decomposeQuadraticSegment(pts):
            p0 = self.cur.nodes[-1].pos
            c1 = (p0[0] + 2 / 3 * (q[0] - p0[0]), p0[1] + 2 / 3 * (q[1] - p0[1]))
            c2 = (p[0] + 2 / 3 * (q[0] - p[0]), p[1] + 2 / 3 * (q[1] - p[1]))
            self._cubic(c1, c2, p)

    def closePath(self):
        c = self.cur
        c.closed = True
        # จุดท้ายที่ซ้ำกับจุดแรก (เช่น "L x0 y0 Z", โค้งกลับจุดแรก, "v0 0z") รวมเข้าจุดแรกทั้งหมด
        while len(c.nodes) > 1 and _near(c.nodes[0].pos, c.nodes[-1].pos):
            last = c.nodes.pop()
            if last.cin:
                c.nodes[0].cin = last.cin
        self.cur = None

    def endPath(self):
        self.cur = None

    def addComponent(self, glyph_name, transformation):
        raise ValueError('ไม่รองรับ component')


def _merge_duplicates(c: Contour) -> None:
    """รวมจุดที่ซ้อนกันติดกันด้วยเส้นตรงยาวศูนย์ (เช่น "v0") — รูปไม่เปลี่ยน แต่ไม่มีจุดซ้อนรกในตัวแก้รูป"""
    merged = [c.nodes[0]]
    for n in c.nodes[1:]:
        prev = merged[-1]
        if _near(prev.pos, n.pos) and prev.cout is None and n.cin is None:
            prev.cout = n.cout
            continue
        merged.append(n)
    c.nodes = merged


def _contours_from(draw) -> list[Contour]:
    b = _Builder()
    draw(b)
    for c in b.contours:
        _merge_duplicates(c)
    contours = [c for c in b.contours if len(c.nodes) >= 2]
    for c in contours:
        for n in c.nodes:
            n.smooth = _is_smooth(n)
    return contours


@dataclass
class Glyph:
    contours: list[Contour] = field(default_factory=list)
    width: float = 1024

    # ------------------------------------------------------------ แปลงไปมา

    @classmethod
    def from_paths(cls, paths: list[str], width: float) -> Glyph:
        return cls(_contours_from(lambda pen: [parse_path(d, pen) for d in paths]), float(width))

    def to_paths(self) -> list[str]:
        parts = []
        for c in self.contours:
            if len(c.nodes) < 2:
                continue
            first = c.nodes[0]
            out = [f'M{fmt(first.x)} {fmt(first.y)}']
            segs = list(c.segments())
            for k, (i, j) in enumerate(segs):
                a, b = c.nodes[i], c.nodes[j]
                if a.cout or b.cin:
                    c1, c2 = a.cout or a.pos, b.cin or b.pos
                    out.append(f'C{fmt(c1[0])} {fmt(c1[1])} {fmt(c2[0])} {fmt(c2[1])} {fmt(b.x)} {fmt(b.y)}')
                elif not (c.closed and k == len(segs) - 1):     # เส้นตรงกลับจุดแรก Z วาดให้เอง
                    out.append(f'L{fmt(b.x)} {fmt(b.y)}')
            if c.closed:
                out.append('Z')
            parts.append(''.join(out))
        return [''.join(parts)] if parts else []

    def draw(self, pen, indices=None) -> None:
        """วาดลง pen ของ fontTools/pathops/Qt — indices = เฉพาะ contour เหล่านี้"""
        for ci, c in enumerate(self.contours):
            if (indices is not None and ci not in indices) or len(c.nodes) < 2:
                continue
            pen.moveTo(c.nodes[0].pos)
            for i, j in c.segments():
                a, b = c.nodes[i], c.nodes[j]
                if a.cout or b.cin:
                    pen.curveTo(a.cout or a.pos, b.cin or b.pos, b.pos)
                else:
                    pen.lineTo(b.pos)
            if c.closed:
                pen.closePath()
            else:
                pen.endPath()

    def copy(self) -> Glyph:
        return copy.deepcopy(self)

    # ------------------------------------------------------------ อ่านข้อมูล

    def node(self, ref: Ref) -> Node:
        return self.contours[ref[0]].nodes[ref[1]]

    def refs(self, indices=None) -> set[Ref]:
        return {(ci, ni) for ci, c in enumerate(self.contours) if indices is None or ci in indices
                for ni in range(len(c.nodes))}

    def node_count(self) -> int:
        return sum(len(c.nodes) for c in self.contours)

    def bounds(self, refs: set[Ref] | None = None) -> tuple[float, float, float, float] | None:
        """กรอบของรูปจริง (รวมโค้ง) — refs = เฉพาะจุดที่เลือก (ใช้ตำแหน่งจุด)"""
        if refs is not None:
            pts = [self.node(r).pos for r in refs]
            if not pts:
                return None
            xs, ys = [p[0] for p in pts], [p[1] for p in pts]
            return min(xs), min(ys), max(xs), max(ys)
        bp = BoundsPen(None)
        self.draw(bp)
        return bp.bounds

    # ------------------------------------------------------------ แก้ไข

    def move(self, refs: set[Ref], dx: float, dy: float) -> None:
        for r in refs:
            self.node(r).move(dx, dy)

    def transform(self, m: tuple[float, float, float, float, float, float], refs: set[Ref] | None = None) -> None:
        """affine (a, b, c, d, e, f): x' = a·x + c·y + e, y' = b·x + d·y + f"""
        a, b, c, d, e, f = m

        def tr(p):
            return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)
        targets = refs if refs is not None else self.refs()
        for r in targets:
            n = self.node(r)
            n.x, n.y = tr(n.pos)
            n.cin = tr(n.cin) if n.cin else None
            n.cout = tr(n.cout) if n.cout else None
        if a * d - b * c < 0:
            # การพลิกทำให้ทิศ contour กลับ — กลับคืนให้ทิศเหมือนเดิม (การเติมสีไม่เปลี่ยน แต่ทิศคงที่ตามแบบฟอนต์)
            full = [ci for ci in {r[0] for r in targets}
                    if all((ci, ni) in targets for ni in range(len(self.contours[ci].nodes)))]
            self.reverse(full)

    def about(self, kind: str, refs: set[Ref] | None = None) -> None:
        """พลิก/หมุนรอบกึ่งกลางของส่วนที่เลือก (ไม่เลือก = ทั้งรูป): flip_h, flip_v, rotate_cw, rotate_ccw"""
        box = self.bounds(refs) if refs else self.bounds()
        if box is None:
            return
        cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        m = {'flip_h': (-1, 0, 0, 1, 2 * cx, 0),
             'flip_v': (1, 0, 0, -1, 0, 2 * cy),
             'rotate_cw': (0, 1, -1, 0, cx + cy, cy - cx),
             'rotate_ccw': (0, -1, 1, 0, cx - cy, cx + cy)}[kind]
        self.transform(m, refs or None)

    def reverse(self, indices) -> None:
        """กลับทิศ contour — ใช้ทำรู (nonzero: contour ในที่วนทิศตรงข้ามกับตัวนอกจะเป็นรู)"""
        for ci in indices:
            c = self.contours[ci]
            nodes = list(reversed(c.nodes))
            for n in nodes:
                n.cin, n.cout = n.cout, n.cin
            if c.closed:        # ให้จุดเริ่มเดิมยังเป็นจุดแรก
                nodes = nodes[-1:] + nodes[:-1]
            c.nodes = nodes

    def delete(self, refs: set[Ref]) -> None:
        """ลบจุด — contour ที่เหลือน้อยกว่า 2 จุดถูกลบทั้ง contour"""
        for ci in sorted({r[0] for r in refs}, reverse=True):
            c = self.contours[ci]
            c.nodes = [n for ni, n in enumerate(c.nodes) if (ci, ni) not in refs]
            if len(c.nodes) < 2:
                del self.contours[ci]

    def set_smooth(self, ref: Ref, smooth: bool) -> None:
        """จุดโค้งต่อเนื่อง: จัด handle สองข้างให้อยู่แนวเดียวกัน (ไม่มี handle = สร้างตามแนวจุดข้างเคียง)"""
        ci, ni = ref
        c = self.contours[ci]
        n = c.nodes[ni]
        n.smooth = smooth
        if not smooth:
            return
        prev = c.nodes[ni - 1] if (ni > 0 or c.closed) else None
        nxt = c.nodes[(ni + 1) % len(c.nodes)] if (ni < len(c.nodes) - 1 or c.closed) else None
        if n.cin and n.cout:
            ax, ay = n.x - n.cin[0], n.y - n.cin[1]
            bx, by = n.cout[0] - n.x, n.cout[1] - n.y
        else:
            p = prev.pos if prev else n.pos
            q = nxt.pos if nxt else n.pos
            ax = bx = q[0] - p[0]
            ay = by = q[1] - p[1]
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        if la + lb < 1e-9:
            return
        ux, uy = (ax / la if la else 0) + (bx / lb if lb else 0), (ay / la if la else 0) + (by / lb if lb else 0)
        u = math.hypot(ux, uy) or 1
        ux, uy = ux / u, uy / u
        len_in = math.hypot(n.x - n.cin[0], n.y - n.cin[1]) if n.cin else (
            math.dist(n.pos, prev.pos) / 3 if prev else 0)
        len_out = math.hypot(n.cout[0] - n.x, n.cout[1] - n.y) if n.cout else (
            math.dist(n.pos, nxt.pos) / 3 if nxt else 0)
        n.cin = (n.x - ux * len_in, n.y - uy * len_in) if len_in else None
        n.cout = (n.x + ux * len_out, n.y + uy * len_out) if len_out else None

    def retract(self, refs: set[Ref]) -> None:
        """ตัด handle — ทำให้เป็นจุดมุม ช่วงที่ติดกันกลายเป็นเส้นตรง"""
        for r in refs:
            n = self.node(r)
            n.cin = n.cout = None
            n.smooth = False

    def add_rect(self, x0: float, y0: float, x1: float, y1: float) -> int:
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        self.contours.append(Contour([Node(x0, y0), Node(x1, y0), Node(x1, y1), Node(x0, y1)]))
        return len(self.contours) - 1

    def add_ellipse(self, x0: float, y0: float, x1: float, y1: float) -> int:
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
        kx, ky = rx * KAPPA, ry * KAPPA
        nodes = [Node(cx, y0, (cx - kx, y0), (cx + kx, y0), True),     # บน → ขวา → ล่าง → ซ้าย (ตามเข็มบนจอ)
                 Node(x1, cy, (x1, cy - ky), (x1, cy + ky), True),
                 Node(cx, y1, (cx + kx, y1), (cx - kx, y1), True),
                 Node(x0, cy, (x0, cy + ky), (x0, cy - ky), True)]
        self.contours.append(Contour(nodes))
        return len(self.contours) - 1

    def add_contours(self, contours: list[Contour]) -> list[int]:
        start = len(self.contours)
        self.contours.extend(copy.deepcopy(contours))
        return list(range(start, len(self.contours)))

    def close_all(self) -> None:
        for c in self.contours:
            c.closed = True

    def boolean(self, op: str, indices) -> list[int]:
        """รวม (union) / ลบ (subtract: contour สุดท้ายลบออกจากที่เหลือ) / ส่วนที่ซ้อน (intersect)

        union ของ contour เดียวหรือทั้งรูป = ลบเส้นที่ซ้อนกันโดยรูยังเป็นรู (คิดการเติมสีจากทุก contour รวมกัน)
        คืนลำดับของ contour ที่ได้
        """
        import pathops
        chosen = sorted(set(indices))
        if not chosen or (op != 'union' and len(chosen) < 2):
            raise ValueError('เลือก contour อย่างน้อย 2 ชิ้น' if op != 'union' else 'ยังไม่ได้เลือก contour')

        def skia(idx) -> pathops.Path:
            p = pathops.Path()
            self.draw(p.getPen(), set(idx))
            return p
        if op == 'union':
            result = skia(chosen)
            result.simplify(fix_winding=True)
        else:
            base = skia(chosen[:-1])
            base.simplify(fix_winding=True)
            kind = {'subtract': pathops.PathOp.DIFFERENCE, 'intersect': pathops.PathOp.INTERSECTION}[op]
            result = pathops.op(base, skia(chosen[-1:]), kind)
        made = _contours_from(result.draw)
        at = chosen[0]
        keep = [c for i, c in enumerate(self.contours) if i not in chosen]
        self.contours = keep[:at] + made + keep[at:]
        return list(range(at, at + len(made)))
