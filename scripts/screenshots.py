"""ภาพหน้าจอสำหรับหน้าเว็บ (docs/img) — ไม่แสดงจอ ไม่แตะค่าตั้งของผู้ใช้

  QT_QPA_PLATFORM=offscreen QT_SCALE_FACTOR=2 \\
    ~/.local/share/kanok/venv/bin/python scripts/screenshots.py [docs/img]

ชุดตัวอย่างสร้างจากไอคอน Lucide (ISC) ที่มากับโปรแกรมใน assets/icons
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix='kanok-shots-'))
for var in ('XDG_CONFIG_HOME', 'XDG_DATA_HOME', 'XDG_CACHE_HOME'):
    os.environ[var] = str(TMP / var.lower())
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(TMP / 'settings'))

from kanok import gui, importer, theme  # noqa: E402
from kanok.compare_dialog import CompareDialog  # noqa: E402
from kanok.editor import GlyphEditor  # noqa: E402
from kanok.export_dialog import ExportDialog  # noqa: E402
from kanok.pixel_editor import PixelEditor  # noqa: E402
from kanok.project import Project  # noqa: E402


def settle(app: QApplication, rounds: int = 8) -> None:
    for _ in range(rounds):
        app.processEvents()


def shot(app: QApplication, widget: QWidget, path: Path) -> None:
    widget.show()
    settle(app)
    widget.grab().save(str(path), 'PNG')
    print(path)


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / 'docs' / 'img')
    out.mkdir(parents=True, exist_ok=True)
    demo = Path(tempfile.gettempdir()) / 'demo-icons'      # path ที่เห็นในภาพ: ไม่มีโฟลเดอร์ของเครื่องที่ถ่าย
    shutil.rmtree(demo, ignore_errors=True)
    shutil.copytree(ROOT / 'assets' / 'icons', demo / 'svg', ignore=shutil.ignore_patterns('LICENSE'))
    selection = demo / 'selection.json'
    project = Project.new('demo-icons', 'di-')
    result = importer.import_sources([demo / 'svg'], project.height)
    project.add_icons(result.icons)
    project.save(selection)

    app = QApplication.instance() or QApplication([])
    app.setApplicationName('kanok')
    theme.load_fonts()
    win = gui.MainWindow()
    win.resize(1280, 800)
    win.open_file(selection)
    by_name = {i.name: i for i in win.project.icons}
    win.select_codes({by_name['palette'].code})
    win.set_theme('light')
    shot(app, win, out / 'main-light.png')
    win.set_theme('dark')
    shot(app, win, out / 'main-dark.png')
    win.set_theme('light')

    pixel = PixelEditor(win, win.project, by_name['sun'], 'แก้แบบพิกเซล: sun')
    pixel.resize(1180, 780)
    pixel.change_grid(48)
    pixel.mode_smooth.setChecked(True)
    pixel._mode_changed()
    pixel.timer.start(0)
    settle(app, 20)
    shot(app, pixel, out / 'pixel.png')
    pixel.reject()

    editor = GlyphEditor(win, win.project, by_name['pen-tool'], 'แก้รูป: pen-tool')
    editor.resize(1180, 780)
    shot(app, editor, out / 'editor.png')
    editor.reject()

    compare = CompareDialog(win, win.project, [by_name['circle'].code, by_name['circle-check'].code],
                            apply=win.apply_glyph, undo=win.undo)     # ส่วนปรับรูปเปิดใช้ (ไม่ได้กด)
    shot(app, compare, out / 'compare.png')
    compare.reject()

    export = ExportDialog(win, win.project, [by_name['palette']])
    export.dest.edit.setText('~/Pictures/demo-icons')          # ไม่ให้เห็นโฟลเดอร์ home ของเครื่องที่ถ่าย
    shot(app, export, out / 'export.png')
    export.reject()

    win.modified = False
    win.close()
    shutil.rmtree(demo, ignore_errors=True)
    shutil.rmtree(TMP, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
