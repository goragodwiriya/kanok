"""ทดสอบตัวแก้รูป (Qt offscreen) และการใช้งานผ่านหน้าต่างหลัก"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from PySide6.QtCore import QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

    from vector_font import build, gui
    from vector_font.editor import GlyphEditor
    from vector_font.verify import verify
except ImportError:
    gui = None

from vector_font.project import Project

from tests.test_engine import HAS_NOWJS, NOWJS_CSS
from tests.test_glyph import area

TMP = tempfile.TemporaryDirectory()


def click(canvas, x, y):
    QTest.mouseClick(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, canvas.screen((x, y)).toPoint())


def drag(canvas, a, b):
    pa, pb = canvas.screen(a).toPoint(), canvas.screen(b).toPoint()
    QTest.mousePress(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pa)
    QTest.mouseMove(canvas, pb)
    QTest.mouseRelease(canvas, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, pb)


@unittest.skipIf(gui is None, 'ไม่มี PySide6')
class EditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{TMP.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def editor(self, project=None, icon=None) -> GlyphEditor:
        dlg = GlyphEditor(None, project or Project.new('t'), icon, 'test')
        dlg.resize(1000, 700)
        dlg.show()
        self.app.processEvents()
        return dlg

    def test_pen_draws_closed_shape(self):
        dlg = self.editor()
        c = dlg.canvas
        c.set_tool('pen')
        for x, y in ((512, 96), (928, 864), (96, 864), (512, 96)):    # คลิกจุดแรกซ้ำ = ปิดเส้น
            click(c, x, y)
        self.assertEqual([(k.closed, len(k.nodes)) for k in c.glyph.contours], [(True, 3)])
        dlg.accept()
        self.assertEqual(dlg.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dlg.result_paths, ['M512 96L928 864L96 864Z'])

    def test_pen_drag_makes_smooth_node(self):
        dlg = self.editor()
        c = dlg.canvas
        c.set_tool('pen')
        click(c, 100, 500)
        drag(c, (500, 100), (700, 100))
        c.finish_pen()
        n = c.glyph.node((0, 1))
        self.assertTrue(n.smooth)
        self.assertEqual(n.pos, (496, 96))                        # จุดจับตาราง 16
        self.assertAlmostEqual(n.cout[0], 700, delta=2)           # handle ตามเมาส์ (ไม่จับตาราง)
        self.assertAlmostEqual(n.cin[0], 2 * n.x - n.cout[0])     # อีกข้างสะท้อนกลับ
        self.assertAlmostEqual(n.cin[1], 2 * n.y - n.cout[1])

    def test_shape_subtract_and_undo(self):
        dlg = self.editor()
        c = dlg.canvas
        c.set_tool('rect')
        drag(c, (128, 128), (896, 896))
        c.set_tool('ellipse')
        drag(c, (384, 384), (640, 640))
        dlg.select_all()
        dlg.boolean('subtract')
        self.assertAlmostEqual(abs(area(c.glyph.to_paths())), 768 ** 2 - 3.14159 * 128 ** 2, delta=40)
        dlg.undo()
        self.assertEqual(len(c.glyph.contours), 2)
        dlg.redo()
        self.assertEqual(len(c.glyph.contours), 2)                # สี่เหลี่ยมมีรู = 2 contour

    def test_drag_node_snaps_and_arrow_nudges(self):
        dlg = self.editor()
        c = dlg.canvas
        c.set_tool('rect')
        drag(c, (128, 128), (512, 512))
        c.set_tool('select')
        drag(c, (128, 128), (100, 100))                           # จับตาราง 16 → 96
        self.assertEqual(c.glyph.node((0, 0)).pos, (96, 96))
        c.selection = {(0, 0)}
        QTest.keyClick(c, Qt.Key.Key_Right)
        self.assertEqual(c.glyph.node((0, 0)).pos, (97, 96))

    def test_reject_keeps_nothing(self):
        dlg = self.editor()
        dlg.canvas.glyph.add_rect(0, 0, 10, 10)
        dlg.dirty = False
        dlg.reject()
        self.assertEqual(dlg.result_paths, [])

    def test_empty_glyph_refused(self):
        dlg = self.editor()
        with mock.patch.object(QMessageBox, 'warning') as warn:
            dlg.accept()
        warn.assert_called_once()
        self.assertNotEqual(dlg.result(), QDialog.DialogCode.Accepted)


@unittest.skipUnless(gui is not None and HAS_NOWJS, 'ไม่มี PySide6 หรือ icomoon ของ Now.js')
class MainWindowEditTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{TMP.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP.name))
        self.path = self.dir / 'selection.json'
        shutil.copyfile(NOWJS_CSS / 'selection.json', self.path)
        self.win = gui.MainWindow()
        self.win.open_file(self.path)

    def tearDown(self):
        self.win.modified = False
        self.win.close()

    def fake_editor(self, change):
        """แทน GlyphEditor.exec: เปิดหน้าต่างจริง ให้ change() แก้ แล้วกด "ใช้รูปนี้" """
        def exec_(dlg):
            change(dlg)
            dlg.accept()
            return dlg.result()
        return mock.patch.object(GlyphEditor, 'exec', exec_)

    def test_edit_glyph_then_verify_reports_info(self):
        def flip(dlg):
            dlg.about('flip_h')
        with self.fake_editor(flip):
            self.win.edit_glyph(0xE967)
        icon = self.win.project.find(0xE967)
        self.assertTrue(icon.edited)
        self.assertTrue(self.win.modified)
        report = verify(self.win.project, build.build(self.win.project).ttf, NOWJS_CSS / 'fonts' / 'icomoon.ttf')
        self.assertTrue(report.ok, report.render())               # แก้รูปตั้งใจ → ไม่ใช่ error
        self.assertTrue(any('แก้รูปแล้ว' in f.message for f in report.findings))
        self.win.undo()
        self.assertFalse(self.win.project.find(0xE967).edited)

    def test_new_icon_and_duplicate(self):
        def draw(dlg):
            dlg.canvas.glyph.add_rect(128, 128, 896, 896)
            dlg.dirty = True
        with self.fake_editor(draw), mock.patch.object(gui.QInputDialog, 'getText', return_value=('box', True)):
            self.win.new_icon()
        box = self.win.selected_icons()
        self.assertEqual([(i.name, i.code) for i in box], [('box', 0xF246)])
        self.win.duplicate_selected()
        self.assertEqual([(i.name, i.code) for i in self.win.selected_icons()], [('box-copy', 0xF247)])
        self.assertEqual(self.win.proxy.rowCount(), 298)


if __name__ == '__main__':
    unittest.main()
