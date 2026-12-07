"""ทดสอบหน้าต่างหลักแบบไม่แสดงจอ (Qt offscreen) — ใช้สำเนาของ icomoon Now.js ไม่แตะไฟล์จริง

กล่องโต้ตอบที่รอผู้ใช้ (QMessageBox, ReportDialog) ถูกแทนด้วยค่าตอบอัตโนมัติ
QSettings เขียนลงโฟลเดอร์ชั่วคราว ไม่ปนกับค่าของผู้ใช้
"""
from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

try:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QMessageBox

    from vector_font import gui
except ImportError:
    gui = None

from tests.test_engine import HAS_NOWJS, NOWJS_CSS
from tests.test_importer import EVENODD

TMP = tempfile.TemporaryDirectory()


@unittest.skipUnless(gui is not None and HAS_NOWJS, 'ไม่มี PySide6 หรือ icomoon ของ Now.js')
class MainWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{TMP.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP.name))
        self.path = self.dir / 'selection.json'
        shutil.copyfile(NOWJS_CSS / 'selection.json', self.path)
        self.win = gui.MainWindow()
        self.assertTrue(self.win.open_file(self.path))
        self.answers = mock.patch.multiple(
            gui.QMessageBox, question=mock.Mock(return_value=QMessageBox.StandardButton.Yes),
            warning=mock.Mock(), information=mock.Mock(), critical=mock.Mock())
        self.answers.start()
        self.reports = []
        self.report = mock.patch.object(gui, 'ReportDialog', side_effect=self._report)
        self.report.start()

    def tearDown(self):
        self.report.stop()
        self.answers.stop()
        self.win.modified = False
        self.win.close()

    def _report(self, parent, title, text, ok=None, folder=None):
        self.reports.append((title, text, ok, folder))
        return mock.Mock()

    def test_open_and_filter(self):
        self.assertEqual(self.win.proxy.rowCount(), 296)
        self.win.search.setText('arrow')
        self.assertTrue(0 < self.win.proxy.rowCount() < 296)
        self.win.search.setText('\\e967')
        self.assertEqual(self.win.proxy.rowCount(), 1)

    def test_rename_undo_redo(self):
        self.win.edit_names(0xE967, ['motorcycle', 'moto'])
        self.assertEqual(self.win.project.find(0xE967).names, ['motorcycle', 'moto'])
        self.assertTrue(self.win.modified)
        self.win.undo()
        self.assertEqual(self.win.project.find(0xE967).names, ['motorcycle'])
        self.win.redo()
        self.assertEqual(self.win.project.find(0xE967).names, ['motorcycle', 'moto'])

    def test_rename_rejected(self):
        self.win.edit_names(0xE967, ['taxi'])           # มีไอคอนอื่นใช้แล้ว
        gui.QMessageBox.warning.assert_called_once()
        self.assertEqual(self.win.project.find(0xE967).names, ['motorcycle'])
        self.assertFalse(self.win.undo_stack)

    def test_delete_and_undo(self):
        self.win.select_codes({0xF245})
        self.win.delete_selected()
        self.assertEqual(self.win.proxy.rowCount(), 295)
        self.assertEqual(self.win.project.next_code(), 0xF246)   # codepoint ที่ลบไม่ถูกแจกซ้ำ
        self.win.undo()
        self.assertEqual(self.win.proxy.rowCount(), 296)

    def test_import_svg_selects_new_icon(self):
        svg = self.dir / 'frame.svg'
        svg.write_text(EVENODD)
        self.win.import_paths([svg])
        self.assertEqual(self.win.proxy.rowCount(), 297)
        selected = self.win.selected_icons()
        self.assertEqual([(i.name, i.code) for i in selected], [('frame', 0xF246)])

    def test_scan_marks_unused(self):
        site = self.dir / 'site'
        site.mkdir()
        (site / 'page.php').write_text('<i class="icon-motorcycle"></i>')
        self.win.settings.scan_roots = [str(site)]
        self.win.start_scan()
        self.win.scan_thread.wait()
        self.app.processEvents()
        self.assertIsNotNone(self.win.model.usage)
        self.win.filter_mode.setCurrentIndex(2)          # มีที่ใช้
        self.assertEqual(self.win.proxy.rowCount(), 1)
        self.win.filter_mode.setCurrentIndex(1)          # ไม่พบที่ใช้
        self.assertEqual(self.win.proxy.rowCount(), 295)

    def test_build_and_verify(self):
        self.win.settings.output_dir = str(self.dir / 'out')
        self.win.build_font()
        self.assertTrue((self.dir / 'out' / 'fonts' / 'icomoon.woff2').is_file())
        self.win.settings.ref_font = str(NOWJS_CSS / 'fonts' / 'icomoon.ttf')
        self.win.settings.ref_css = str(NOWJS_CSS / 'fonts.css')
        self.win.verify_font()
        title, text, ok, _ = self.reports[-1]
        self.assertTrue(ok, text)

    def test_save_round_trip(self):
        self.win.edit_tags(0xE967, ['bike', 'motor'])
        self.assertTrue(self.win.save())
        self.assertFalse(self.win.modified)
        again = gui.Project.load(self.path)
        self.assertEqual(again.find(0xE967).tags, ['bike', 'motor'])


if __name__ == '__main__':
    unittest.main()
