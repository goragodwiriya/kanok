"""ภาพพิกเซลขาวดำสำหรับตัววาดแบบพิกเซล และการแปลงเป็นเส้น (ไม่ขึ้นกับ Qt)

ตาราง w×h ช่อง ครอบกรอบไอคอน (สูง = height ของชุด) — ช่องละ height/h หน่วย
แปลงเป็นเส้นได้สองแบบ:
- to_paths(): ขอบเหลี่ยมตรงตามช่องทุกจุด — ไล่ขอบของช่องที่ระบาย ให้ด้านในอยู่ทางขวาของเส้นเสมอ
  (แกน y ชี้ลง) ขอบนอกจึงวนตามเข็ม รูวนทวนเข็ม เติมสีแบบ nonzero ได้ถูกโดยไม่ต้องรวมรูปเพิ่ม
- smooth_paths(): ขอบเรียบ — เส้นทแยงตรง มุมมน คงมุมจริงของรูปเหลี่ยม (คิดจากขอบช่องเอง ไม่ใช้ vtracer)
"""
from __future__ import annotations

import math

from .project import fmt


class Bitmap:
    def __init__(self, w: int, h: int, data: bytes | bytearray | None = None):
        if w < 1 or h < 1:
            raise ValueError('ขนาดตารางต้องมากกว่า 0')
        self.w, self.h = w, h
        self.data = bytearray(data) if data is not None else bytearray(w * h)
        if len(self.data) != w * h:
            raise ValueError('ข้อมูลไม่ตรงกับขนาดตาราง')

    # ------------------------------------------------------------ อ่าน/เขียนช่อง

    def inside(self, x: int, y: int) -> bool:
        return 0 <= x < self.w and 0 <= y < self.h

    def get(self, x: int, y: int) -> int:
        return self.data[y * self.w + x] if self.inside(x, y) else 0

    def set(self, x: int, y: int, value: int) -> None:
        if self.inside(x, y):
            self.data[y * self.w + x] = 1 if value else 0

    def copy(self) -> Bitmap:
        return Bitmap(self.w, self.h, self.data)

    def count(self) -> int:
        return sum(self.data)

    def __eq__(self, other) -> bool:
        return isinstance(other, Bitmap) and (self.w, self.h, self.data) == (other.w, other.h, other.data)

    # ------------------------------------------------------------ วาด

    def line(self, x0: int, y0: int, x1: int, y1: int, value: int) -> None:
        """เส้นตรงแบบ Bresenham — ลากเมาส์เร็วแล้วไม่ขาดเป็นจุด ๆ"""
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x0 < x1 else -1), (1 if y0 < y1 else -1)
        err = dx + dy
        while True:
            self.set(x0, y0, value)
            if x0 == x1 and y0 == y1:
                return
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy

    def fill(self, x: int, y: int, value: int) -> int:
        """ถังเท: ระบายช่องที่ติดกัน (บน ล่าง ซ้าย ขวา) ที่มีค่าเดียวกับจุดเริ่ม — คืนจำนวนช่องที่เปลี่ยน"""
        if not self.inside(x, y):
            return 0
        target = self.get(x, y)
        value = 1 if value else 0
        if target == value:
            return 0
        stack, changed = [(x, y)], 0
        while stack:
            cx, cy = stack.pop()
            if self.inside(cx, cy) and self.get(cx, cy) == target:
                self.set(cx, cy, value)
                changed += 1
                stack += [(cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)]
        return changed

    def rect(self, x0: int, y0: int, x1: int, y1: int, value: int, filled: bool = False) -> None:
        """สี่เหลี่ยมจากมุมถึงมุม (รวมช่องปลายทั้งสอง) — filled = ระบายเต็ม ไม่งั้นแค่ขอบหนาหนึ่งช่อง"""
        xa, xb = sorted((x0, x1))
        ya, yb = sorted((y0, y1))
        for y in range(ya, yb + 1):
            for x in range(xa, xb + 1):
                if filled or x in (xa, xb) or y in (ya, yb):
                    self.set(x, y, value)

    def ellipse(self, x0: int, y0: int, x1: int, y1: int, value: int, filled: bool = False) -> None:
        """วงรีในกรอบมุมถึงมุม — ช่องที่จุดกึ่งกลางอยู่ในวงรี ขอบ = ช่องในวงที่มีด้านติดช่องนอกวง"""
        xa, xb = sorted((x0, x1))
        ya, yb = sorted((y0, y1))
        cx, cy = (xa + xb + 1) / 2, (ya + yb + 1) / 2
        rx, ry = (xb - xa + 1) / 2, (yb - ya + 1) / 2
        cells = {(x, y) for y in range(ya, yb + 1) for x in range(xa, xb + 1)
                 if ((x + 0.5 - cx) / rx) ** 2 + ((y + 0.5 - cy) / ry) ** 2 <= 1.0}
        for x, y in cells:
            if filled or any(n not in cells for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
                self.set(x, y, value)

    def clear(self) -> None:
        self.data = bytearray(self.w * self.h)

    def invert(self) -> None:
        self.data = bytearray(1 - v for v in self.data)

    def flip_h(self) -> None:
        self.data = bytearray(self.get(self.w - 1 - x, y) for y in range(self.h) for x in range(self.w))

    def flip_v(self) -> None:
        self.data = bytearray(self.get(x, self.h - 1 - y) for y in range(self.h) for x in range(self.w))

    def rotate_cw(self) -> None:
        self._turn(clockwise=True)

    def rotate_ccw(self) -> None:
        self._turn(clockwise=False)

    def _turn(self, clockwise: bool) -> None:
        """หมุน 90° รอบกึ่งกลางตาราง ขนาดตารางคงเดิม (ความสูงตารางคือความสูงไอคอน เปลี่ยนไม่ได้)
        ตารางจัตุรัสหมุนได้ครบ — ตารางไม่จัตุรัส ส่วนที่ล้นขอบหายไป
        คิดเป็นสองเท่าของระยะจากกึ่งกลาง (จำนวนเต็ม): ตามเข็มในแกน y ชี้ลง จุด (u, v) มาจาก (v, -u)"""
        w, h = self.w, self.h
        out = bytearray(w * h)
        for y in range(h):
            for x in range(w):
                u2, v2 = 2 * x + 1 - w, 2 * y + 1 - h
                su2, sv2 = (v2, -u2) if clockwise else (-v2, u2)
                out[y * w + x] = self.get((su2 + w - 1) // 2, (sv2 + h - 1) // 2)
        self.data = out

    def shift(self, dx: int, dy: int) -> None:
        """เลื่อนทั้งภาพ — ส่วนที่ล้นขอบหายไป"""
        self.data = bytearray(self.get(x - dx, y - dy) for y in range(self.h) for x in range(self.w))

    def bounds(self) -> tuple[int, int, int, int] | None:
        """กรอบของช่องที่ระบาย (x0, y0, x1, y1) แบบไม่รวมปลาย — None = ว่าง"""
        xs = [i % self.w for i, v in enumerate(self.data) if v]
        if not xs:
            return None
        ys = [i // self.w for i, v in enumerate(self.data) if v]
        return min(xs), min(ys), max(xs) + 1, max(ys) + 1

    def fit_scale(self, margin: float = 0) -> float:
        """อัตราย่อ/ขยายที่ทำให้รูปเต็มตาราง (เว้นขอบ margin ช่อง) โดยไม่บิดสัดส่วน"""
        box = self.bounds()
        if box is None:
            return 1.0
        x0, y0, x1, y1 = box
        return max(0.01, min((self.w - 2 * margin) / (x1 - x0), (self.h - 2 * margin) / (y1 - y0)))

    def scaled(self, sx: float, sy: float, origin: tuple[float, float], target: tuple[float, float]) -> Bitmap:
        """ย่อ/ขยายตัวรูป (ตารางขนาดเดิม): จุด origin ของรูปเดิมไปอยู่ที่ target ในรูปใหม่
        คิดเป็นพื้นที่ — ช่องใหม่ที่รูปคลุมตั้งแต่ครึ่งหนึ่งนับว่าระบาย และตอนย่อ ทุกช่องเดิมได้อย่างน้อยหนึ่งช่องใหม่
        (ที่คลุมตั้งแต่ 20%) เส้นหนาหนึ่งช่องจึงไม่ขาดหาย · ส่วนที่ล้นตารางหายไป"""
        w, h = self.w, self.h
        (ox, oy), (tx, ty) = origin, target
        cover = [0.0] * (w * h)
        hit = set()
        for i, v in enumerate(self.data):
            if not v:
                continue
            x, y = i % w, i // w
            ax, ay = tx + (x - ox) * sx, ty + (y - oy) * sy
            bx, by = ax + sx, ay + sy
            for cy in range(max(0, math.floor(ay)), min(h, math.ceil(by))):
                fy = min(by, cy + 1) - max(ay, cy)
                for cx in range(max(0, math.floor(ax)), min(w, math.ceil(bx))):
                    cover[cy * w + cx] += fy * (min(bx, cx + 1) - max(ax, cx))
            hx, hy = math.floor((ax + bx) / 2), math.floor((ay + by) / 2)
            if 0 <= hx < w and 0 <= hy < h:
                hit.add(hy * w + hx)
        return Bitmap(w, h, bytes(1 if c >= 0.5 - 1e-9 or (i in hit and c >= 0.2) else 0
                                  for i, c in enumerate(cover)))

    def resized(self, w: int, h: int) -> Bitmap:
        """ย่อ/ขยายตาราง (เลือกช่องใกล้สุด)"""
        out = Bitmap(w, h)
        for y in range(h):
            for x in range(w):
                out.set(x, y, self.get(x * self.w // w, y * self.h // h))
        return out

    # ------------------------------------------------------------ แปลงเป็นเส้น

    def contours(self, join_diagonal: bool = False) -> list[list[tuple[int, int]]]:
        """ขอบของช่องที่ระบาย เป็นรายการจุดบนเส้นตาราง (มุมเท่านั้น ไม่มีจุดกลางเส้นตรง)
        join_diagonal: ช่องที่แตะกันแค่ทแยงนับเป็นรูปเดียวกัน (เส้นทแยงหนาหนึ่งช่องเป็นเส้นเดียว ใช้กับขอบเรียบ)"""
        edges: dict[tuple[int, int], list[tuple[int, int]]] = {}

        def add(a, b):
            edges.setdefault(a, []).append(b)
        for y in range(self.h):
            for x in range(self.w):
                if not self.get(x, y):
                    continue
                if not self.get(x, y - 1):
                    add((x, y), (x + 1, y))             # บน: ซ้าย → ขวา
                if not self.get(x + 1, y):
                    add((x + 1, y), (x + 1, y + 1))     # ขวา: บน → ล่าง
                if not self.get(x, y + 1):
                    add((x + 1, y + 1), (x, y + 1))     # ล่าง: ขวา → ซ้าย
                if not self.get(x - 1, y):
                    add((x, y + 1), (x, y))             # ซ้าย: ล่าง → บน
        loops = []
        while edges:
            start = next(iter(edges))
            loop, prev, cur = [start], None, start
            while True:
                options = edges[cur]
                if len(options) == 1 or prev is None:
                    nxt = options[0]
                else:
                    # มุมที่ช่องแตะกันแค่ทแยง: เลี้ยวขวา = แยกเป็นคนละรูป · เลี้ยวซ้าย = ต่อเป็นรูปเดียว (ไม่ไขว้เป็นเลข 8)
                    d_in = (cur[0] - prev[0], cur[1] - prev[1])
                    turn = (d_in[1], -d_in[0]) if join_diagonal else (-d_in[1], d_in[0])
                    nxt = next((o for o in options if (o[0] - cur[0], o[1] - cur[1]) == turn), options[0])
                options.remove(nxt)
                if not options:
                    del edges[cur]
                prev, cur = cur, nxt
                if cur == start:
                    break
                loop.append(cur)
            loops.append(_corners(loop))
        return loops

    def to_paths(self, height: float = 1024) -> tuple[list[str], float]:
        """เส้นแบบขอบเหลี่ยม — คืน (paths, ความกว้าง) ในพิกัดไอคอน"""
        unit = height / self.h
        parts = []
        for loop in self.contours():
            pts = [f'{fmt(x * unit)} {fmt(y * unit)}' for x, y in loop]
            parts.append('M' + 'L'.join(pts) + 'Z')
        return ([''.join(parts)] if parts else []), round(self.w * unit, 3)



def _corners(loop: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """ตัดจุดที่อยู่กลางเส้นตรง เหลือแต่มุม"""
    n = len(loop)
    out = []
    for i, p in enumerate(loop):
        a, c = loop[i - 1], loop[(i + 1) % n]
        if (p[0] - a[0]) * (c[1] - p[1]) != (p[1] - a[1]) * (c[0] - p[0]):
            out.append(p)
    return out or loop


def smooth_paths(bitmap: Bitmap, height: float = 1024, passes: int = 3) -> tuple[list[str], float]:
    """เส้นแบบขอบเรียบ — คิดจากขอบช่องเอง (vtracer เดินตามขั้นบันไดพิกเซลเป๊ะ ใช้ทำให้เรียบไม่ได้)

    1. จุดกึ่งกลางของขอบทีละช่อง: ขั้นบันไดสม่ำเสมอ (เส้นทแยง เส้นเอียง) เรียงเป็นเส้นตรงพอดี
    2. เกลี่ยจุด (เฉลี่ยกับจุดข้าง ๆ passes รอบ — จุดบนเส้นตรงยังอยู่บนเส้นเดิม) ยิ่งมากยิ่งเรียบ แต่รายละเอียดเล็กหาย
    3. ใช้จุดเป็นจุดควบคุมของเส้นโค้งกำลังสองต่อเนื่อง (แบบ TrueType: จุดบนเส้นอยู่กึ่งกลางระหว่างจุดควบคุม)
       ยกเว้น "มุมจริง" = มุมที่ขอบทั้งสองข้างยาวตั้งแต่ 1/16 ของความสูง (อย่างน้อย 2 ช่อง) — สี่เหลี่ยม ตัว L คงมุมคม
    4. ตัดจุดควบคุมที่แทบอยู่ในแนวเดียวกัน (คลาดไม่เกิน 0.06 ช่อง) และรวมช่วงที่ตรงเป็นเส้นเดียว — path เล็กลงหลายเท่า
    ช่องที่แตะกันแค่ทแยงต่อเป็นรูปเดียว เส้นทแยงหนาหนึ่งช่องจึงเป็นเส้นเรียบ ไม่ใช่จุดเรียงกัน
    """
    unit = height / bitmap.h
    width = round(bitmap.w * unit, 3)
    # ค่าตั้งไว้สำหรับตาราง 32 ช่อง — ตารางละเอียดกว่า ช่องเล็กลง ต้องเกลี่ยหลายรอบขึ้นและมุมจริงต้องยาวขึ้น (เป็นจำนวนช่อง)
    # ไม่งั้นขั้นบันไดของเส้นโค้งที่ยาวไม่เท่ากันยังเป็นคลื่นเล็ก ๆ และกลายเป็นมุมคมจุกจิก
    rounds = max(passes, round(passes * bitmap.h / 32))
    hard_min = max(2, round(bitmap.h / 16))
    parts = []
    for loop in bitmap.contours(join_diagonal=True):
        d = _smooth_loop(loop, unit, rounds, hard_min)
        if d:
            parts.append(d)
    return ([''.join(parts)] if parts else []), width


def _smooth_loop(corners: list[tuple[int, int]], unit: float, passes: int, hard_min: int = 2) -> str:
    n = len(corners)
    edges = []
    for i in range(n):
        (ax, ay), (bx, by) = corners[i], corners[(i + 1) % n]
        length = abs(bx - ax) + abs(by - ay)
        edges.append(((ax, ay), ((bx - ax) / length, (by - ay) / length), length))
    points: list[tuple[float, float, bool]] = []          # (x, y, มุมจริง = จุดบนเส้น)
    for i, (a, (dx, dy), length) in enumerate(edges):
        if length >= hard_min and edges[i - 1][2] >= hard_min:
            points.append((a[0], a[1], True))
        points += [(a[0] + dx * (k + 0.5), a[1] + dy * (k + 0.5), False) for k in range(length)]
    points = _simplify_loop(_relax(points, passes), 0.06)
    m = len(points)
    first = next((i for i, p in enumerate(points) if p[2]), None)
    if first is None:                                      # ไม่มีมุมจริง: เริ่มที่กึ่งกลางของสองจุดแรก
        a, b = points[-1], points[0]
        start, order = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), points
    else:
        order = points[first + 1:] + points[:first + 1]
        start = points[first][:2]
    segs: list[tuple] = []                                 # ('L', ปลาย) | ('Q', ควบคุม, ปลาย)
    for i, (x, y, on) in enumerate(order):
        if on:
            segs.append(('L', (x, y)))
            continue
        nx, ny, n_on = order[(i + 1) % m]
        end = (nx, ny) if n_on else ((x + nx) / 2, (y + ny) / 2)
        segs.append(('Q', (x, y), end))
    return _emit(start, segs, unit)


def _emit(start: tuple[float, float], segs: list[tuple], unit: float) -> str:
    """เขียน path: โค้งที่จุดควบคุมอยู่บนเส้นตรง = เส้นตรง · เส้นตรงที่ต่อกันในแนวเดียวกัน = เส้นเดียว"""
    def straight(a, c, b) -> bool:
        return abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) <= 1e-6 * max(
            1.0, math.hypot(b[0] - a[0], b[1] - a[1]))
    pts: list[tuple] = []
    cur = start
    for seg in segs:
        if seg[0] == 'Q' and straight(cur, seg[1], seg[2]):
            seg = ('L', seg[2])
        if seg[0] == 'L' and pts and pts[-1][0] == 'L' and straight(pts[-1][1], cur, seg[1]):
            pts[-1] = ('L', pts[-1][1], seg[1])            # ต่อเส้นตรงเดิมออกไป
        elif seg[0] == 'L':
            pts.append(('L', cur, seg[1]))
        else:
            pts.append(('Q', cur, seg[1], seg[2]))
        cur = seg[-1]
    if pts and pts[-1][0] == 'L' and _key(pts[-1][-1], unit) == _key(start, unit):
        pts.pop()                                          # เส้นตรงกลับจุดเริ่ม: Z ปิดให้แล้ว
    out = [f'M{fmt(start[0] * unit)} {fmt(start[1] * unit)}']
    last = _key(start, unit)
    for seg in pts:
        end = _key(seg[-1], unit)
        if seg[0] == 'L':
            if end != last:
                out.append(f'L{end[0]} {end[1]}')
        else:
            c = _key(seg[2], unit)
            out.append(f'Q{c[0]} {c[1]} {end[0]} {end[1]}')
        last = end
    return ''.join(out) + 'Z'


def _relax(points: list[tuple[float, float, bool]], passes: int) -> list[tuple[float, float, bool]]:
    """เฉลี่ยแบบ 1/4, 1/2, 1/4 กับจุดข้างเคียง — มุมจริงไม่ขยับ"""
    n = len(points)
    for _ in range(passes if n > 4 else 0):
        points = [p if p[2] else ((points[i - 1][0] + 2 * p[0] + points[(i + 1) % n][0]) / 4,
                                  (points[i - 1][1] + 2 * p[1] + points[(i + 1) % n][1]) / 4, False)
                  for i, p in enumerate(points)]
    return points


def _key(p: tuple[float, float], unit: float) -> tuple[str, str]:
    """ทศนิยมหนึ่งตำแหน่งพอ — ตอน build ฟอนต์ปัดพิกัดเป็นจำนวนเต็มอยู่แล้ว"""
    return fmt(round(p[0] * unit, 1)), fmt(round(p[1] * unit, 1))


def _simplify_loop(points: list[tuple[float, float, bool]], tolerance: float) -> list[tuple[float, float, bool]]:
    """Douglas–Peucker บนเส้นปิด — มุมจริงต้องอยู่เสมอ (ตัดเป็นช่วงที่มุมจริง)"""
    n = len(points)
    if n < 8:
        return points
    anchors = [i for i, p in enumerate(points) if p[2]]
    if not anchors:
        far = max(range(n), key=lambda i: (points[i][0] - points[0][0]) ** 2 + (points[i][1] - points[0][1]) ** 2)
        anchors = [0, far] if far else [0]
    out = []
    for k, a in enumerate(anchors):
        b = anchors[(k + 1) % len(anchors)]
        chain = [points[(a + i) % n] for i in range(((b - a) % n or n) + 1)]
        out += _douglas_peucker(chain, tolerance)[:-1]     # จุดปลายเป็นจุดแรกของช่วงถัดไป
    return out


def _douglas_peucker(chain: list, tolerance: float) -> list:
    keep = [False] * len(chain)
    keep[0] = keep[-1] = True
    stack = [(0, len(chain) - 1)]
    while stack:
        i, j = stack.pop()
        (ax, ay, _), (bx, by, _) = chain[i], chain[j]
        dx, dy = bx - ax, by - ay
        norm = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for k in range(i + 1, j):
            x, y, _ = chain[k]
            dist = abs(dy * (x - ax) - dx * (y - ay)) / norm if norm else math.hypot(x - ax, y - ay)
            if dist > best:
                best, idx = dist, k
        if idx > 0 and best > tolerance:
            keep[idx] = True
            stack += [(i, idx), (idx, j)]
    return [p for p, k in zip(chain, keep) if k]
