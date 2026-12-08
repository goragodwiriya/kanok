"""ทดสอบการแปลงภาพเป็นไอคอน (ไม่ใช้เครือข่าย) — ต้องมี vtracer/picosvg (venv)"""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PIL import Image, ImageDraw

try:
    import vtracer  # noqa: F401

    from vector_font import trace
    from vector_font.importer import import_sources
except ImportError:
    trace = None

from tests.test_glyph import area


def png(draw, size=(400, 300), bg=255, mode='L') -> bytes:
    img = Image.new(mode, size, bg)
    draw(ImageDraw.Draw(img))
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


def square_with_hole(d):
    d.rectangle((100, 50, 300, 250), fill=0)
    d.rectangle((170, 120, 230, 180), fill=255)


@unittest.skipIf(trace is None, 'ไม่มี vtracer/picosvg')
class TraceTest(unittest.TestCase):
    def test_square_with_hole_fitted(self):
        icon = trace.image_to_icon(png(square_with_hole), 'box')
        self.assertEqual(icon.width, 1024)
        self.assertIn('แปลงจากภาพ', icon.warnings[0])
        # ตัดขอบแล้ววางกลางกรอบ เว้นขอบ 6.25%: สี่เหลี่ยม 200 พิกเซล → 896 หน่วย, รู 60/200 ของด้าน
        expected = 896 ** 2 - (896 * 60 / 200) ** 2
        self.assertAlmostEqual(abs(area(icon.paths)), expected, delta=expected * 0.03)

    def test_dark_background_inverted_automatically(self):
        light = trace.image_to_icon(png(square_with_hole), 'a')
        dark = trace.image_to_icon(png(lambda d: (d.rectangle((100, 50, 300, 250), fill=255),
                                                  d.rectangle((170, 120, 230, 180), fill=0)), bg=0), 'b')
        self.assertAlmostEqual(abs(area(dark.paths)), abs(area(light.paths)), delta=abs(area(light.paths)) * 0.03)

    def test_transparent_background(self):
        def logo(d):
            d.ellipse((120, 40, 280, 200), fill=(20, 20, 20, 255))
        icon = trace.image_to_icon(png(logo, bg=(0, 0, 0, 0), mode='RGBA'), 'dot')
        r = 448                                            # วงกลมเต็มกรอบ 896/2
        self.assertAlmostEqual(abs(area(icon.paths)), 3.14159 * r * r, delta=3.14159 * r * r * 0.03)

    def test_manual_threshold_and_errors(self):
        grey = png(lambda d: d.rectangle((100, 100, 200, 200), fill=180))
        with self.assertRaises(ValueError):                # เกณฑ์ต่ำกว่าสีเทา = ไม่มีรูป
            trace.image_to_icon(grey, 'g', opts=trace.TraceOptions(threshold=100, invert=False))
        icon = trace.image_to_icon(grey, 'g', opts=trace.TraceOptions(threshold=200, invert=False))
        self.assertGreater(abs(area(icon.paths)), 100000)
        with self.assertRaises(ValueError):
            trace.image_to_icon(b'not an image', 'x')
        with self.assertRaises(ValueError):
            trace.image_to_icon(png(lambda d: None), 'blank')

    def test_importer_accepts_images(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'Company Logo.png'
            path.write_bytes(png(square_with_hole))
            result = import_sources([path])
        self.assertEqual(result.errors, [])
        self.assertEqual(result.icons[0].name, 'company-logo')


@unittest.skipIf(trace is None, 'ไม่มี vtracer/picosvg')
class TraceDialogTest(unittest.TestCase):
    def test_dialog(self):
        try:
            from PySide6.QtWidgets import QApplication, QDialog
            from vector_font.project import Project
            from vector_font.trace_dialog import TraceDialog
        except ImportError:
            self.skipTest('ไม่มี PySide6')
        app = QApplication.instance() or QApplication([])
        dlg = TraceDialog(None, Project.new('t'), png(square_with_hole), 'box', 'test.png')
        self.assertIsNotNone(dlg.icon)
        self.assertTrue(dlg.edit_btn.isEnabled())
        dlg.invert.setCurrentIndex(2)                       # กลับสี → พื้นกลายเป็นรูป
        dlg.retrace()
        app.processEvents()
        self.assertIsNotNone(dlg.icon)
        dlg.name.setText('bad name')
        dlg.finish(False)
        self.assertNotEqual(dlg.result(), QDialog.DialogCode.Accepted)
        dlg.name.setText('box-logo')
        dlg.finish(True)
        self.assertEqual((dlg.result(), dlg.icon.name, dlg.edit_after), (QDialog.DialogCode.Accepted, 'box-logo', True))


if __name__ == '__main__':
    unittest.main()
