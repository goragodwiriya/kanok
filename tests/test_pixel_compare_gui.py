"""ทดสอบหน้าต่างวาดแบบพิกเซลและหน้าต่างเปรียบเทียบ (Qt offscreen) รวมถึงการเรียกจากหน้าต่างหลัก"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    import pathops  # noqa: F401
    from PySide6.QtCore import QPoint, QSettings, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QDialog

    from kanok import build, gui
    from kanok.compare_dialog import CompareDialog
    from kanok.pixel_editor import MARGIN, PixelEditor
except ImportError:
    gui = None

from kanok.project import IconData, Project

from tests.test_engine import HAS_NOWJS, NOWJS_CSS
from tests.test_glyph import area

TMP = tempfile.TemporaryDirectory()
SQ = 'M256 256L768 256L768 768L256 768Z'


def cell(canvas, x, y) -> QPoint:
    return QPoint(int(MARGIN + (x + 0.5) * canvas.zoom), int(MARGIN + (y + 0.5) * canvas.zoom))


def stroke(canvas, a, b, button=None):
    button = button or Qt.MouseButton.LeftButton
    QTest.mousePress(canvas, button, Qt.KeyboardModifier.NoModifier, cell(canvas, *a))
    QTest.mouseMove(canvas, cell(canvas, *b))
    QTest.mouseRelease(canvas, button, Qt.KeyboardModifier.NoModifier, cell(canvas, *b))


@unittest.skipIf(gui is None, 'ไม่มี PySide6/pathops')
class PixelEditorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{TMP.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def editor(self, project=None, icon=None, grid=16) -> PixelEditor:
        dlg = PixelEditor(None, project or Project.new('t'), icon, 'test')
        dlg.resize(1100, 760)
        dlg.show()
        self.app.processEvents()
        dlg.change_grid(grid)
        dlg.history.clear()
        return dlg

    def test_rect_becomes_exact_outline(self):
        dlg = self.editor()
        c = dlg.canvas
        dlg.set_tool('rect')
        dlg.filled_btn.setChecked(True)
        stroke(c, (2, 2), (13, 13))
        self.assertEqual(c.bitmap.count(), 144)
        dlg.finish(False)
        self.assertEqual(dlg.result(), QDialog.DialogCode.Accepted)
        self.assertEqual(dlg.result_paths, ['M128 128L896 128L896 896L128 896Z'])   # ช่องละ 64 หน่วย
        self.assertEqual((dlg.result_width, dlg.result_grid), (1024, 16))

    def test_mirror_erase_undo_redo(self):
        dlg = self.editor()
        c = dlg.canvas
        dlg.mirror_btn.setChecked(True)
        stroke(c, (1, 1), (3, 1))
        self.assertEqual(c.bitmap.count(), 6)                       # 3 ช่อง + เงาอีกฝั่ง
        self.assertTrue(c.bitmap.get(14, 1))
        stroke(c, (1, 1), (1, 1), Qt.MouseButton.RightButton)       # ปุ่มขวา = ลบ (สมมาตรด้วย)
        self.assertEqual(c.bitmap.count(), 4)
        dlg.undo()
        self.assertEqual(c.bitmap.count(), 6)
        dlg.undo()
        self.assertEqual(c.bitmap.count(), 0)
        dlg.redo()
        self.assertEqual(c.bitmap.count(), 6)

    def test_fill_rotate_shortcuts(self):
        dlg = self.editor()
        c = dlg.canvas
        dlg.set_tool('line')
        stroke(c, (0, 8), (15, 8))
        dlg.set_tool('fill')
        stroke(c, (3, 3), (3, 3))
        self.assertEqual(c.bitmap.count(), 16 * 9)                  # ครึ่งบน + เส้น
        QTest.keyClick(c, Qt.Key.Key_BracketRight)                  # ] = หมุนตามเข็ม
        self.assertTrue(c.bitmap.get(15, 0) and not c.bitmap.get(0, 0))
        QTest.keyClick(c, Qt.Key.Key_Left)                          # ลูกศร = เลื่อนทั้งภาพ
        self.assertFalse(c.bitmap.get(15, 0))
        self.assertEqual(len(dlg.history), 4)

    def test_existing_icon_rasterized_then_regridded(self):
        p = Project.new('t')
        p.add_icons([IconData('box', [SQ], 1024, grid=16)])
        dlg = self.editor(p, p.icons[0], grid=16)
        self.assertEqual(dlg.canvas.bitmap.count(), 64)              # 512/64 = 8 ช่องต่อด้าน
        dlg.change_grid(32)                                          # ยังไม่แก้: แปลงจากเส้นใหม่ (ไม่ย่อขยายช่อง)
        self.assertEqual(dlg.canvas.bitmap.count(), 256)
        dlg.finish(False)
        self.assertAlmostEqual(abs(area(dlg.result_paths)), 512 * 512)
        self.assertEqual(dlg.result_grid, 16)                         # ไอคอนเดิมคง grid เดิม (ฟอนต์ไม่เลื่อนรูป)

    def test_smooth_mode(self):
        dlg = self.editor()
        dlg.set_tool('ellipse')
        dlg.filled_btn.setChecked(True)
        stroke(dlg.canvas, (2, 2), (13, 13))
        dlg.mode_smooth.setChecked(True)
        dlg.convert()
        self.assertIn('Q', ''.join(dlg.result_paths))                # มีเส้นโค้ง
        self.assertTrue(dlg.smooth_row.isVisible())
        self.assertAlmostEqual(abs(area(dlg.result_paths)), 3.14159 * 384 ** 2, delta=3.14159 * 384 ** 2 * 0.06)

    def test_scale_dialog_fit_undo_and_cancel(self):
        from kanok.pixel_editor import ScaleDialog
        dlg = self.editor(grid=32)
        dlg.canvas.bitmap.rect(4, 4, 11, 11, 1, filled=True)       # 8×8 มุมซ้ายบน
        dlg.canvas.update()
        sd = ScaleDialog(dlg)
        sd.margin.setValue(2)
        sd.fit()                                                    # 28/8 = 350% วางกลาง
        self.assertEqual(sd.percent.value(), 350)
        self.assertEqual(dlg.canvas.bitmap.bounds(), (2, 2, 30, 30))
        sd.accept()
        self.assertEqual(len(dlg.history), 1)
        dlg.undo()
        self.assertEqual(dlg.canvas.bitmap.bounds(), (4, 4, 12, 12))
        sd = ScaleDialog(dlg)
        sd.percent.setValue(50)
        self.assertEqual(dlg.canvas.bitmap.count(), 16)              # เห็นผลบนตารางทันที
        sd.reject()
        self.assertEqual(dlg.canvas.bitmap.count(), 64)              # ยกเลิก = คืนรูปเดิม

    def test_scale_existing_icon_from_outlines(self):
        from kanok.pixel_editor import ScaleDialog
        p = Project.new('t')
        p.add_icons([IconData('box', [SQ], 1024, grid=16)])
        dlg = self.editor(p, p.icons[0], grid=128)
        self.assertIn(128, [dlg.grid_combo.itemData(i) for i in range(dlg.grid_combo.count())])
        sd = ScaleDialog(dlg)
        self.assertTrue(sd.from_vector)
        sd.percent.setValue(150)
        self.assertEqual(dlg.canvas.bitmap.bounds(), (16, 16, 112, 112))    # 64 ช่อง × 1.5 รอบกึ่งกลาง
        sd.accept()
        self.assertFalse(dlg.pristine)

    def test_empty_refused(self):
        dlg = self.editor()
        dlg.finish(False)
        self.assertNotEqual(dlg.result(), QDialog.DialogCode.Accepted)
        self.assertFalse(dlg.ok_btn.isEnabled())


@unittest.skipIf(gui is None, 'ไม่มี PySide6/pathops')
class CompareDialogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{TMP.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.p = Project.new('t')
        self.p.add_icons([IconData('box', [SQ], 1024), IconData('small', ['M0 0L256 0L256 256L0 256Z'], 1024)])
        self.a, self.b = (i.code for i in self.p.icons)

    def apply(self, code, paths):
        self.p.set_glyph(code, paths, self.p.find(code).width)
        return True

    def test_pair_fit_and_views(self):
        dlg = CompareDialog(None, self.p, [self.b, self.a], apply=self.apply, undo=lambda: None)
        dlg.show()
        self.app.processEvents()
        m = dlg.metrics
        self.assertFalse(m.same_size or m.same_position)
        self.assertEqual(dlg.verdict.text(), 'ไม่ตรงกัน')
        self.assertEqual(dlg.view.grid, 16)                            # ไม่มี grid ในชุด = 16 ช่อง
        for cells in (0, 64):
            dlg.grid_combo.setCurrentIndex(dlg.grid_combo.findData(cells))
            self.assertEqual(dlg.view.grid, cells)
        for mode, chip in dlg.mode_chips.items():
            chip.setChecked(True)
            self.assertFalse(dlg.grab().isNull(), mode)
        self.assertEqual(dlg.fit_target(), 'a')
        self.assertIn('icon-small', dlg.target_chips['a'].text())       # ปุ่มบอกชื่อไอคอนที่จะถูกปรับ
        dlg.run_fit()                                                  # small → ขยายและย้ายให้ตรงกับ box
        self.assertEqual(self.p.find(self.b).paths, ['M256 256H768V768H256V256Z'])
        self.assertEqual(dlg.verdict.text(), 'ซ้อนทับกันพอดี')
        self.assertTrue(dlg.undo_btn.isEnabled())

    def test_fit_b_to_a(self):
        """เลือกสลับฝั่งไว้ (ตัวที่จะแก้อยู่ฝั่ง B) ก็ปรับ B ให้ตรงกับ A ได้ — A ไม่เปลี่ยน"""
        dlg = CompareDialog(None, self.p, [self.a, self.b], apply=self.apply, undo=lambda: None)
        dlg.set_fit_target('b')
        self.assertEqual((dlg.fit_target(), dlg.fit_btn.text(), dlg.fit_to.itemText(0)),
                         ('b', 'ปรับ B', 'ให้ตรงกับ A'))
        dlg.swap()                                                     # ตัวที่จะปรับย้ายฝั่งไปพร้อมรูป
        self.assertEqual((dlg.fit_target(), dlg.picker_a.current().code), ('a', self.b))
        dlg.swap()
        self.assertEqual(dlg.fit_target(), 'b')
        dlg.run_fit()
        self.assertEqual(self.p.find(self.b).paths, ['M256 256H768V768H256V256Z'])
        self.assertEqual(self.p.find(self.a).paths, [SQ])
        self.assertEqual(dlg.picker_b.current().code, self.b)         # ยังเลือกตัวเดิมหลังโหลดชุดใหม่

    def test_center_in_em_box(self):
        dlg = CompareDialog(None, self.p, [self.a, self.b], apply=self.apply, undo=lambda: None)
        mark_a, text_a = dlg.center_lines[0]
        mark_b, text_b = dlg.center_lines[1]
        self.assertEqual(mark_a.text(), '✓')                           # box อยู่กึ่งกลางกรอบพอดี
        self.assertIn('อยู่กึ่งกลาง', text_a.text())
        self.assertEqual(mark_b.text(), '✕')                           # small อยู่มุมซ้ายบน
        self.assertIn('−384, −384', text_b.text().replace('-', '−'))
        dlg.set_fit_target('b')
        dlg.fit_to.setCurrentIndex(dlg.fit_to.findData('center'))
        self.assertFalse(dlg.keep_aspect.isEnabled())
        self.assertEqual(dlg.fit_mode.currentData(), 'both')
        dlg.run_fit()
        self.assertEqual(self.p.find(self.b).paths, ['M384 384H640V640H384V384Z'])   # ย้ายอย่างเดียว
        self.assertEqual(dlg.center_lines[1][0].text(), '✓')

    def test_fit_needs_own_icon(self):
        dlg = CompareDialog(None, self.p, [self.a, self.b])          # ไม่ส่ง apply = ปรับไม่ได้
        self.assertFalse(dlg.fit_btn.isEnabled())
        self.assertIsNone(dlg.fit_target())

    def test_side_from_file_cannot_be_fitted(self):
        """A มาจากไฟล์: ปุ่มปรับ A ปิด แล้วเลือกฝั่ง B ให้เอง"""
        folder = Path(tempfile.mkdtemp(dir=TMP.name))
        svg = folder / 'ref.svg'
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"><path d="M0 0H512V512H0Z"/></svg>')
        dlg = CompareDialog(None, self.p, [self.a, self.b], apply=self.apply, undo=lambda: None)
        self.assertTrue(dlg.picker_a.load_file(svg))
        self.assertFalse(dlg.target_chips['a'].isEnabled())
        self.assertEqual(dlg.fit_target(), 'b')
        self.assertTrue(dlg.fit_btn.isEnabled())

    def test_whole_set_against_built_font(self):
        folder = Path(tempfile.mkdtemp(dir=TMP.name))
        font = folder / 't.ttf'
        font.write_bytes(build.build(self.p).ttf)
        dlg = CompareDialog(None, self.p, reference=str(font))
        dlg.start_set()
        dlg.job.wait()
        self.app.processEvents()
        self.assertIn('เทียบได้ 2 คู่ · ซ้อนทับพอดี 2', dlg.set_status.text())
        self.assertEqual(dlg.table.rowCount(), 0)                     # เฉพาะที่ไม่ตรง: ไม่มี
        dlg.only_bad.setChecked(False)
        self.assertEqual(dlg.table.rowCount(), 2)
        dlg.open_row(0)
        self.assertEqual(dlg.pages.currentIndex(), 0)
        self.assertFalse(dlg.picker_b.is_own())
        self.assertEqual(dlg.picker_a.current().code, dlg.picker_b.current().code)


@unittest.skipUnless(gui is not None and HAS_NOWJS, 'ไม่มี PySide6 หรือ icomoon ของ Now.js')
class MainWindowPixelCompareTest(unittest.TestCase):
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

    def test_pixel_edit_and_new(self):
        def flip(dlg):
            dlg.command('flip_h')
            dlg.finish(False)
            return dlg.result()
        before = list(self.win.project.find(0xE967).paths)
        with mock.patch.object(PixelEditor, 'exec', flip):
            self.win.pixel_icon(0xE967)
        icon = self.win.project.find(0xE967)
        self.assertTrue(icon.edited)
        self.assertNotEqual(icon.paths, before)
        self.win.undo()
        self.assertEqual(self.win.project.find(0xE967).paths, before)

        def draw(dlg):
            dlg.canvas.bitmap.rect(4, 4, 20, 20, 1, filled=True)
            dlg.finish(False)
            return dlg.result()
        with mock.patch.object(PixelEditor, 'exec', draw), \
                mock.patch.object(gui.QInputDialog, 'getText', return_value=('pixel-box', True)):
            self.win.pixel_icon(new=True)
        [new] = self.win.selected_icons()
        self.assertEqual((new.name, new.grid), ('pixel-box', new.grid))
        self.assertGreater(new.grid, 0)

    def test_compare_prefills_selection_and_fits(self):
        a, b = (i.code for i in self.win.project.icons[5:7])
        self.win.select_codes({a, b})
        seen = {}

        def run(dlg):
            seen['pair'] = (dlg.picker_a.current().code, dlg.picker_b.current().code)
            dlg.run_fit()
            seen['verdict'] = dlg.metrics.same_position
            dlg.undo_fit()
            return 0
        with mock.patch.object(CompareDialog, 'exec', run):
            self.win.compare_icons()
        self.assertEqual(seen['pair'], (a, b))
        self.assertTrue(seen['verdict'])
        self.assertFalse(self.win.project.find(a).edited)            # ย้อนกลับแล้ว


if __name__ == '__main__':
    unittest.main()
