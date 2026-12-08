"""ทดสอบการส่งออกไอคอนเป็น SVG PNG ICO (export.py, หน้าต่างส่งออก, คำสั่ง vector-font export)"""
from __future__ import annotations

import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from PIL import Image
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QDialog

    from vector_font import export, gui
    from vector_font.export_dialog import ExportDialog
except ImportError:
    export = None

from vector_font.project import IconData, Project

TMP = tempfile.TemporaryDirectory()
SQ = 'M256 256L768 256L768 768L256 768Z'


def project() -> Project:
    p = Project.new('demo', 'd-')
    p.add_icons([IconData('box', [SQ], 1024), IconData('wide', ['M0 0L2048 0L2048 1024L0 1024Z'], 2048)])
    return p


@unittest.skipIf(export is None, 'ไม่มี PySide6/Pillow')
class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{TMP.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.p = project()
        self.box, self.wide = self.p.icons

    def test_svg_frames(self):
        o = export.ExportOptions(color='#123456')
        svg = export.svg_text(self.p, self.box, o)
        self.assertIn('viewBox="0 0 1024 1024"', svg)                # กรอบไอคอนแบบ IcoMoon
        self.assertIn(f'<path d="{SQ}" fill="#123456"/>', svg)
        self.assertIn('<title>d-box</title>', svg)
        crop = export.svg_text(self.p, self.box, export.ExportOptions(crop=True, padding=0.25, background='#fff'))
        self.assertIn('viewBox="128 128 768 768"', crop)              # รูป 512 + ขอบข้างละ 25%
        self.assertIn('<rect x="128" y="128" width="768" height="768" fill="#fff"/>', crop)
        self.assertIn('viewBox="0 0 2048 1024"', export.svg_text(self.p, self.wide, o))

    def test_png_is_square_and_centered(self):
        img = Image.open(io.BytesIO(export.png_bytes(self.p, self.box, 64, export.ExportOptions(color='#ff0000'))))
        self.assertEqual((img.size, img.mode), ((64, 64), 'RGBA'))
        self.assertEqual(img.getpixel((32, 32)), (255, 0, 0, 255))
        self.assertEqual(img.getpixel((4, 4))[3], 0)                   # พื้นโปร่งใส
        wide = Image.open(io.BytesIO(export.png_bytes(self.p, self.wide, 64, export.ExportOptions())))
        self.assertEqual(wide.getpixel((32, 4))[3], 0)                 # กว้าง 2:1 วางกลาง แถบบนว่าง
        self.assertEqual(wide.getpixel((32, 32))[3], 255)
        solid = Image.open(io.BytesIO(export.png_bytes(self.p, self.box, 16, export.ExportOptions(background='#00ff00'))))
        self.assertEqual(solid.getpixel((0, 0)), (0, 255, 0, 255))

    def test_ico_has_every_size(self):
        data = export.ico_bytes(self.p, self.box, [16, 48, 32, 300], export.ExportOptions())
        self.assertEqual(sorted(Image.open(io.BytesIO(data)).info['sizes']), [(16, 16), (32, 32), (48, 48)])
        with self.assertRaises(ValueError):
            export.ico_bytes(self.p, self.box, [512], export.ExportOptions())

    def test_planned_names_and_write(self):
        folder = Path(tempfile.mkdtemp(dir=TMP.name))
        one = export.planned(self.p, [self.box], folder, export.ExportOptions(png_sizes=[32]))
        self.assertEqual([f.name for f, *_ in one], ['d-box.svg', 'd-box.png'])
        o = export.ExportOptions(svg=False, png_sizes=[16, 32], ico_sizes=[16], names='code')
        code = f'{self.box.code:x}'
        self.assertEqual([f.name for f, *_ in export.planned(self.p, [self.box], folder, o)],
                         [f'{code}-16.png', f'{code}-32.png', f'{code}.ico'])
        written = export.export_icons(self.p, self.p.icons, folder, o)
        self.assertEqual(len(written), 6)
        self.assertTrue(all(f.stat().st_size > 0 for f in written))

    def test_cli(self):
        from vector_font.__main__ import main
        src = Path(tempfile.mkdtemp(dir=TMP.name)) / 'selection.json'
        self.p.save(src)
        out = src.parent / 'out'
        with mock.patch('sys.stdout', new=io.StringIO()):
            self.assertEqual(main(['export', str(src), '-o', str(out), '--png', '24', '--icon', 'wide']), 0)
        self.assertEqual(sorted(f.name for f in out.iterdir()), ['d-wide.png'])
        with mock.patch('sys.stderr', new=io.StringIO()):
            self.assertEqual(main(['export', str(src), '-o', str(out), '--icon', 'nope']), 1)

    def test_dialog_exports_and_remembers(self):
        qs = QSettings(f'{TMP.name}/export.ini', QSettings.Format.IniFormat)
        folder = Path(tempfile.mkdtemp(dir=TMP.name))
        dlg = ExportDialog(None, self.p, [self.box], qs)
        dlg.dest.edit.setText(str(folder))
        dlg.ico.setChecked(True)
        dlg.png_chips[128].setChecked(True)                            # PNG 64 + 128
        self.assertIn('d-box-64.png', dlg.files.text())
        dlg.start()
        dlg.job.wait()
        self.app.processEvents()
        self.assertEqual(dlg.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(sorted(f.name for f in dlg.written), ['d-box-128.png', 'd-box-64.png', 'd-box.ico', 'd-box.svg'])
        again = ExportDialog(None, self.p, [], qs)                    # ไม่ได้เลือก = ทั้งชุด และจำค่าเดิม
        self.assertEqual(again.scope.currentData(), 'all')
        self.assertTrue(again.ico.isChecked() and again.png_chips[128].isChecked())
        self.assertEqual(again.dest.text(), str(folder))

    def test_main_window_reports(self):
        win = gui.MainWindow()
        src = Path(tempfile.mkdtemp(dir=TMP.name)) / 'selection.json'
        self.p.save(src)
        win.open_file(src)
        folder = src.parent / 'png'

        def run(dlg):
            dlg.dest.edit.setText(str(folder))
            dlg.start()
            dlg.job.wait()
            QApplication.processEvents()
            return dlg.result()
        with mock.patch.object(ExportDialog, 'exec', run), mock.patch.object(gui, 'ReportDialog') as report:
            win.export_images()
        self.assertTrue(report.called)
        self.assertTrue((folder / 'd-box.svg').exists())
        win.modified = False
        win.close()


if __name__ == '__main__':
    unittest.main()
