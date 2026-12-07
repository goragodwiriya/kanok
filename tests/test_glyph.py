"""ทดสอบโครงสร้างเส้น (glyph.py) — แปลงไปกลับ, แก้จุด, พลิกหมุน, รวม/เจาะ"""
from __future__ import annotations

import unittest

from fontTools.pens.areaPen import AreaPen
from fontTools.svgLib.path import parse_path

from vector_font.glyph import Glyph
from vector_font.project import PATH_DATA, Project

from tests.test_engine import HAS_NOWJS, NOWJS_CSS

try:
    import pathops  # noqa: F401
    HAS_PATHOPS = True
except ImportError:
    HAS_PATHOPS = False

SQUARE = 'M0 0L100 0L100 100L0 100Z'


def area(paths) -> float:
    pen = AreaPen(None)
    for d in paths:
        parse_path(d, pen)
    return pen.value


class GlyphTest(unittest.TestCase):
    def test_round_trip_simple(self):
        g = Glyph.from_paths([SQUARE], 100)
        self.assertEqual(len(g.contours), 1)
        self.assertEqual(len(g.contours[0].nodes), 4)
        self.assertEqual(g.to_paths(), ['M0 0L100 0L100 100L0 100Z'])

    def test_quadratic_and_arc_become_cubic(self):
        g = Glyph.from_paths(['M0 0Q50 100 100 0ZM200 0A50 50 0 1 1 300 0Z'], 400)
        self.assertTrue(all('Q' not in d and 'A' not in d for d in g.to_paths()))
        self.assertAlmostEqual(area(g.to_paths()), area(['M0 0Q50 100 100 0ZM200 0A50 50 0 1 1 300 0Z']), delta=1)

    def test_duplicate_points_merged(self):
        g = Glyph.from_paths(['M0 0L100 0L100 0L100 100L0 100L0 0v0 0Z'], 100)
        self.assertEqual(len(g.contours[0].nodes), 4)

    def test_single_point_contour_dropped(self):
        self.assertEqual(Glyph.from_paths(['M0 960Z'], 512).contours, [])

    def test_smooth_detection_and_toggle(self):
        g = Glyph.from_paths([], 1024)
        g.add_ellipse(0, 0, 100, 100)
        self.assertTrue(all(n.smooth for n in g.contours[0].nodes))
        g2 = Glyph.from_paths(g.to_paths(), 1024)
        self.assertTrue(all(n.smooth for n in g2.contours[0].nodes))
        g.add_rect(0, 0, 10, 10)
        g.set_smooth((1, 0), True)
        n = g.node((1, 0))
        self.assertTrue(n.smooth and n.cin and n.cout)

    def test_flip_keeps_direction_and_area(self):
        g = Glyph.from_paths(['M0 0L100 0L50 80Z'], 100)
        before = area(g.to_paths())
        g.about('flip_h')
        self.assertAlmostEqual(area(g.to_paths()), before)       # ทิศไม่กลับ (พื้นที่มีเครื่องหมายเท่าเดิม)
        self.assertEqual(g.bounds(), (0, 0, 100, 80))
        g.about('flip_v')
        self.assertEqual(g.node((0, 0)).pos, (100, 80))

    def test_rotate(self):
        g = Glyph.from_paths(['M0 0L200 0L200 100L0 100Z'], 200)
        g.about('rotate_cw')
        self.assertEqual(g.bounds(), (50, -50, 150, 150))
        g.about('rotate_ccw')
        self.assertEqual(g.bounds(), (0, 0, 200, 100))

    def test_reverse_makes_hole_and_back(self):
        g = Glyph.from_paths([SQUARE], 100)
        g.add_rect(25, 25, 75, 75)
        self.assertAlmostEqual(area(g.to_paths()), 2 * area([SQUARE]) * (1 + 0.25) / 2)   # ทิศเดียวกัน = รวม
        g.reverse([1])
        self.assertAlmostEqual(abs(area(g.to_paths())), 10000 - 2500)
        g.reverse([1])
        self.assertEqual(g.node((1, 0)).pos, (25, 25))           # จุดเริ่มเดิม

    def test_delete_nodes(self):
        g = Glyph.from_paths([SQUARE + 'M200 0L300 0L300 100Z'], 300)
        g.delete({(0, 1), (1, 0), (1, 1)})
        self.assertEqual([len(c.nodes) for c in g.contours], [3])

    def test_close_all_and_paths_valid(self):
        g = Glyph.from_paths(['M0 0L100 0L100 100'], 100)
        self.assertFalse(g.contours[0].closed)
        g.close_all()
        d, = g.to_paths()
        self.assertTrue(d.endswith('Z') and PATH_DATA.match(d))

    @unittest.skipUnless(HAS_PATHOPS, 'ไม่มี skia-pathops')
    def test_boolean(self):
        g = Glyph.from_paths(['M0 0L100 0L100 100L0 100Z'], 200)
        g.add_rect(50, 50, 150, 150)
        g.boolean('union', [0, 1])
        self.assertEqual(len(g.contours), 1)
        self.assertAlmostEqual(abs(area(g.to_paths())), 17500)
        g.add_ellipse(60, 60, 90, 90)
        g.boolean('subtract', [0, 1])
        self.assertAlmostEqual(abs(area(g.to_paths())), 17500 - 3.14159 * 15 ** 2, delta=3)
        h = Glyph.from_paths(['M0 0L100 0L100 100L0 100Z'], 200)
        h.add_rect(50, 50, 150, 150)
        h.boolean('intersect', [0, 1])
        self.assertAlmostEqual(abs(area(h.to_paths())), 2500)
        with self.assertRaises(ValueError):
            h.boolean('subtract', [0])

    @unittest.skipUnless(HAS_PATHOPS, 'ไม่มี skia-pathops')
    def test_union_keeps_holes(self):
        """รวมทั้งรูป = ลบเส้นซ้อน โดยรูที่วนทิศตรงข้ามยังเป็นรู"""
        g = Glyph.from_paths([SQUARE], 100)
        g.add_rect(25, 25, 75, 75)
        g.reverse([1])
        g.add_rect(80, 80, 120, 120)
        g.boolean('union', [0, 1, 2])
        self.assertAlmostEqual(abs(area(g.to_paths())), 10000 - 2500 + 1600 - 400)


@unittest.skipUnless(HAS_NOWJS, 'ไม่มี icomoon ของ Now.js')
class NowJsGlyphRoundTripTest(unittest.TestCase):
    def test_all_icons_round_trip(self):
        """ทุกไอคอนอ่านแล้วเขียนกลับ: รูปเท่าเดิม และเขียนซ้ำได้ข้อความเดิม (ไม่เพี้ยนสะสม)"""
        project = Project.load(NOWJS_CSS / 'selection.json')
        for icon in project.icons:
            out = Glyph.from_paths(icon.paths, icon.width).to_paths()
            a0, a1 = area(icon.paths), area(out)
            self.assertLess(abs(a0 - a1) / max(abs(a0), 1), 1e-5, icon.name)
            self.assertEqual(Glyph.from_paths(out, icon.width).to_paths(), out, icon.name)
            self.assertTrue(all(PATH_DATA.match(d) for d in out), icon.name)


if __name__ == '__main__':
    unittest.main()
