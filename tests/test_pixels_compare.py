"""ทดสอบตัววาดแบบพิกเซล (pixels.py) และการเปรียบเทียบรูป (compare.py)"""
from __future__ import annotations

import unittest

from kanok import pixels
from kanok.project import PATH_DATA, IconData, Project

from tests.test_engine import HAS_NOWJS, NOWJS_CSS
from tests.test_glyph import area

try:
    import pathops  # noqa: F401
    import PySide6  # noqa: F401

    from kanok import compare
except ImportError:
    compare = None


def bitmap(rows: list[str]) -> pixels.Bitmap:
    b = pixels.Bitmap(len(rows[0]), len(rows))
    for y, row in enumerate(rows):
        for x, ch in enumerate(row):
            b.set(x, y, ch == '#')
    return b


def rows_of(b: pixels.Bitmap) -> list[str]:
    return [''.join('#' if b.get(x, y) else '.' for x in range(b.w)) for y in range(b.h)]


class BitmapTest(unittest.TestCase):
    def test_transforms(self):
        b = bitmap(['##.', '#..', '...'])
        c = b.copy()
        c.rotate_cw()
        self.assertEqual(rows_of(c), ['.##', '..#', '...'])
        c.rotate_ccw()
        self.assertEqual(c, b)
        for _ in range(4):
            c.rotate_ccw()
        self.assertEqual(c, b)
        c.flip_h()
        self.assertEqual(rows_of(c), ['.##', '..#', '...'])
        c.flip_v()
        self.assertEqual(rows_of(c), ['...', '..#', '.##'])
        c.shift(-1, 0)
        self.assertEqual(rows_of(c), ['...', '.#.', '##.'])
        c.invert()
        self.assertEqual(c.count(), 6)

    def test_rotate_keeps_grid(self):
        """ตารางไม่จัตุรัส: หมุนในตารางเดิม (ความสูงตาราง = ความสูงไอคอน) ส่วนที่ล้นหาย"""
        b = bitmap(['....', '####', '....'])
        b.rotate_cw()
        self.assertEqual((b.w, b.h), (4, 3))
        self.assertEqual(rows_of(b), ['.#..', '.#..', '.#..'])

    def test_rect_and_ellipse(self):
        b = pixels.Bitmap(6, 6)
        b.rect(4, 4, 1, 1, 1)
        self.assertEqual(b.count(), 12)                          # ขอบ 4×4
        b.clear()
        b.rect(1, 1, 4, 4, 1, filled=True)
        self.assertEqual(b.count(), 16)
        b.clear()
        b.ellipse(0, 0, 7, 7, 1, filled=True)                    # วงกลม 8 ช่องในตาราง 6×6: ล้นขอบได้
        c = pixels.Bitmap(8, 8)
        c.ellipse(0, 0, 7, 7, 1, filled=True)
        self.assertEqual(rows_of(c)[0], '..####..')
        self.assertEqual(rows_of(c)[3], '########')
        ring = pixels.Bitmap(8, 8)
        ring.ellipse(0, 0, 7, 7, 1)
        self.assertEqual(rows_of(ring)[3], '#......#')
        self.assertLess(ring.count(), c.count())

    def test_line_and_fill(self):
        b = pixels.Bitmap(5, 5)
        b.line(0, 0, 4, 4, 1)
        self.assertEqual([b.get(i, i) for i in range(5)], [1] * 5)
        self.assertEqual(b.fill(4, 0, 1), 10)                 # สามเหลี่ยมบนขวาของเส้นทแยง
        self.assertEqual(b.fill(4, 0, 1), 0)                  # เทซ้ำบนสีเดิม = ไม่เปลี่ยน
        self.assertEqual(b.resized(10, 10).count(), 4 * b.count())

    def test_outline_exact(self):
        """พื้นที่ของเส้นต้องเท่าจำนวนช่องที่ระบายพอดี — รวมรู และช่องที่แตะกันแค่ทแยง"""
        b = bitmap(['#####',
                    '#...#',
                    '#.#.#',
                    '#...#',
                    '#####',
                    '.....',
                    '#.#..',
                    '.#...'])
        paths, width = b.to_paths(800)                         # ช่องละ 100 หน่วย
        self.assertEqual(width, 500)
        self.assertTrue(all(PATH_DATA.match(d) for d in paths))
        self.assertAlmostEqual(abs(area(paths)), b.count() * 100 * 100)
        self.assertEqual(len(b.contours()), 6)                 # กรอบนอก รูใน จุดกลาง และสามช่องทแยงแยกกัน

    def test_scale_content(self):
        """ย่อ/ขยายตัวรูปในตารางเดิม: พื้นที่ตามอัตราส่วนกำลังสอง เส้นหนาหนึ่งช่องไม่ขาดตอนย่อ"""
        b = pixels.Bitmap(32, 32)
        b.rect(8, 8, 15, 15, 1, filled=True)                       # 8×8
        self.assertEqual(b.bounds(), (8, 8, 16, 16))
        big = b.scaled(2, 2, (12, 12), (12, 12))
        self.assertEqual((big.count(), big.bounds()), (256, (4, 4, 20, 20)))
        small = b.scaled(0.5, 0.5, (12, 12), (16, 16))              # ย่อแล้ววางกลางตาราง
        self.assertEqual((small.count(), small.bounds()), (16, (14, 14, 18, 18)))
        line = pixels.Bitmap(32, 32)
        line.line(2, 29, 29, 2, 1)
        thin = line.scaled(0.6, 0.6, (16, 16), (16, 16))
        loops = thin.contours(join_diagonal=True)
        self.assertEqual(len(loops), 1)                              # ยังต่อกันเป็นเส้นเดียว
        self.assertAlmostEqual(b.fit_scale(2), 3.5)                 # (32 - 4) / 8
        self.assertIsNone(pixels.Bitmap(4, 4).bounds())

    def test_smooth_scales_with_grid(self):
        """ตารางละเอียด: ขอบเรียบของวงกลมยังเรียบ (ไม่มีมุมคมจุกจิก) และใกล้รูปจริง"""
        import math
        b = pixels.Bitmap(128, 128)
        b.ellipse(16, 16, 111, 111, 1, filled=True)
        [d] = pixels.smooth_paths(b)[0]
        self.assertEqual(d.count('L'), 0)                            # ไม่มีมุมจริงบนวงกลม
        self.assertAlmostEqual(abs(area([d])) / (math.pi * 384 ** 2), 1, delta=0.01)
        self.assertLess(len(d), 4000)                                # ลดจุดแล้ว path ไม่บวม

    def test_empty(self):
        self.assertEqual(pixels.Bitmap(8, 8).to_paths()[0], [])

    def test_smooth(self):
        """ขอบเรียบ: สี่เหลี่ยมคงมุมคม · เส้นทแยงหนึ่งช่องเป็นรูปเดียวเรียบ · วงกลมพื้นที่ใกล้ของเดิม · เติมสีถูกทั้งรู"""
        sq = pixels.Bitmap(16, 16)
        sq.rect(4, 4, 11, 11, 1, filled=True)
        paths, width = pixels.smooth_paths(sq)
        self.assertEqual((paths, width), (['M256 256L768 256L768 768L256 768Z'], 1024))
        line = pixels.Bitmap(16, 16)
        line.line(1, 14, 14, 1, 1)
        [d] = pixels.smooth_paths(line)[0]
        self.assertEqual(d.count('M'), 1)                          # ต่อกันเป็นรูปเดียว (ไม่ใช่ 14 จุด)
        self.assertLessEqual(d.count('Q') + d.count('L'), 24)      # ด้านยาวเป็นเส้นตรงเส้นเดียว (ขอบช่องมี 56 ช่วง)
        ring = pixels.Bitmap(16, 16)
        ring.ellipse(1, 1, 14, 14, 1, filled=True)
        ring.ellipse(4, 4, 11, 11, 0, filled=True)
        paths, _ = pixels.smooth_paths(ring)
        self.assertTrue(all(PATH_DATA.match(d) for d in paths))
        self.assertAlmostEqual(abs(area(paths)) / (ring.count() * 64 * 64), 1, delta=0.05)
        self.assertEqual(pixels.smooth_paths(pixels.Bitmap(4, 4)), ([], 1024))


@unittest.skipIf(compare is None, 'ไม่มี pathops/PySide6')
class CompareTest(unittest.TestCase):
    SQ = 'M100 100L500 100L500 500L100 500Z'

    def shape(self, d, label='x', width=1024):
        return compare.Shape(label, [d], width)

    def test_identical_and_shifted(self):
        a = self.shape(self.SQ)
        m = compare.measure(a, self.shape(self.SQ))
        self.assertTrue(m.same_size and m.same_position and m.fits)
        self.assertGreater(m.iou, 0.995)
        moved = compare.measure(a, self.shape(compare.transformed([self.SQ], (1, 0, 0, 1, 200, 0))[0]))
        self.assertTrue(moved.same_size)
        self.assertFalse(moved.same_position)
        self.assertEqual(moved.offset, (200, 0))
        self.assertAlmostEqual(moved.iou, 1 / 3, delta=0.01)    # ทับกันครึ่ง: 0.5 / 1.5

    def test_hole_counts_as_empty(self):
        ring = self.shape(self.SQ + 'M200 200L200 400L400 400L400 200Z')
        m = compare.measure(ring, self.shape(self.SQ))
        self.assertAlmostEqual(m.a_area, 400 * 400 - 200 * 200)
        self.assertAlmostEqual(m.iou, 0.75, delta=0.01)

    def test_fit(self):
        a = self.shape('M0 0L200 0L200 100L0 100Z')
        b = self.shape(self.SQ)
        kept = compare.measure(compare.fit(a, b), b)
        self.assertTrue(kept.same_position)
        self.assertEqual(tuple(round(v) for v in kept.a_size), (400, 200))        # รักษาสัดส่วน
        stretched = compare.measure(compare.fit(a, b, keep_aspect=False), b)
        self.assertTrue(stretched.same_size and stretched.fits)
        only_pos = compare.measure(compare.fit(a, b, mode='position'), b)
        self.assertEqual(tuple(round(v) for v in only_pos.a_size), (200, 100))

    def test_center_in_em_box(self):
        """กึ่งกลางกรอบตัวอักษร = (ความกว้าง/2, ความสูง/2) — SQ อยู่ที่ (300, 300) ห่างกึ่งกลาง 512 ไป −212"""
        a = self.shape(self.SQ)
        box = compare.measure(a, a).a_box
        self.assertEqual(compare.center_offset(box, 1024, 1024), (-212, -212))
        self.assertFalse(compare.is_centered((-212, -212)))
        both = compare.measure(compare.center(a, 1024), a).a_box
        self.assertTrue(compare.is_centered(compare.center_offset(both, 1024, 1024)))
        self.assertEqual(tuple(round(v) for v in both), (312, 312, 712, 712))     # ย้ายอย่างเดียว ไม่ย่อขยาย
        only_x = compare.measure(compare.center(a, 1024, 'x'), a).a_box
        self.assertEqual(tuple(round(v) for v in only_x), (312, 100, 712, 500))
        wide = compare.measure(compare.center(self.shape(self.SQ, width=2048), 1024, 'y'), a).a_box
        self.assertEqual(tuple(round(v) for v in wide), (100, 312, 500, 712))      # แนวตั้งตามความสูงของชุด
        with self.assertRaises(ValueError):
            compare.center(self.shape(''), 1024)

    def test_baseline_shift_round_trip(self):
        p = Project.new('t')
        p.add_icons([IconData('box', [self.SQ], 1024, grid=24)])
        s = compare.from_icon(p, p.icons[0])
        self.assertAlmostEqual(s.shift, 1024 / 48, places=3)   # grid 24: ฟอนต์วาดต่ำกว่าพิกัดไอคอน 21.33 หน่วย (แกน y ชี้ลง)
        self.assertNotEqual(s.paths, [self.SQ])
        self.assertEqual(compare.to_icon_paths(s), ['M100 100H500V500H100V100Z'])     # รูปเดิม (เขียนแบบ SVGPathPen)

    def test_pair(self):
        a = [compare.Shape('a', [self.SQ], 1024, code=1, names=['a', 'alias']), compare.Shape('b', [self.SQ], 1024, code=2, names=['b'])]
        b = [compare.Shape('x', [self.SQ], 1024, code=2, names=['alias'])]
        self.assertEqual([(x.label, y.label) for x, y in compare.pair(a, b, 'code')], [('b', 'x')])
        self.assertEqual([(x.label, y.label) for x, y in compare.pair(a, b, 'name')], [('a', 'x')])


@unittest.skipUnless(compare is not None and HAS_NOWJS, 'ไม่มี pathops/PySide6 หรือ icomoon ของ Now.js')
class NowJsCompareTest(unittest.TestCase):
    def test_set_matches_its_built_font(self):
        """ชุดไอคอนเทียบกับฟอนต์ที่ build จากชุดนั้นเอง ต้องซ้อนทับพอดีทุกตัว (วัดด้วยภาพ ไม่ใช่ boolean ของเส้น)"""
        p = Project.load(NOWJS_CSS / 'selection.json')
        rows = compare.compare_sets(compare.from_project(p), compare.load_shapes(NOWJS_CSS / 'fonts' / 'icomoon.ttf'))
        self.assertEqual(len(rows), len(p.icons))
        bad = [(a.label, round(m.iou, 3)) for a, _b, m in rows if not (m.fits and m.same_size and m.same_position)]
        self.assertEqual(bad, [])


if __name__ == '__main__':
    unittest.main()
