"""หน้าต่างหลัก Vector Font — จัดการชุดไอคอน: ดู ค้นหา นำเข้า ลบ เปลี่ยนชื่อ สแกนการใช้งาน build และตรวจ

python -m vector_font.gui [selection.json]   (ปกติเปิดผ่าน bin/vector-font-gui หรือเมนูโปรแกรม)

- แก้ได้เฉพาะชื่อคลาสและแท็ก codepoint ของไอคอนเดิมแก้ไม่ได้
- การแก้ทุกครั้งย้อนกลับได้ (Ctrl+Z) และยังไม่ลงไฟล์จนกว่าจะบันทึก
- build เขียนลงโฟลเดอร์ผลลัพธ์ของโปรแกรม ไม่แตะโปรเจ็คที่ใช้ฟอนต์ — การนำไปใช้จริงเป็นขั้นตอนแยก
"""
from __future__ import annotations

import copy
import json
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QProcess, QSettings, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QPalette
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QFileDialog, QHBoxLayout,
                               QInputDialog, QLabel,
                               QLineEdit, QListView, QListWidget, QMainWindow, QMessageBox, QProgressBar, QPushButton,
                               QSizePolicy, QSplitter, QStackedWidget, QToolBar, QVBoxLayout, QWidget)

from . import __version__, ai, build, css, preview, scanner
from . import settings as S
from .dialogs import ImportOptionsDialog, NewProjectDialog, ReportDialog, SettingsDialog
from .project import CLASS_NAME, IconData, Project
from .widgets import DetailsPanel, IconDelegate, IconFilter, IconModel, thumb_grid

APP_ID = 'vector-font'
APP_DIR = Path(__file__).resolve().parent.parent
APP_ICON_FILE = APP_DIR / 'assets' / 'icon.svg'
NOWJS_SELECTION = Path('/mnt/Server/htdocs/now.js/adminframework/Now/css/selection.json')
IMPORT_FILTER = 'ไอคอนและฟอนต์ (*.svg *.zip *.ttf *.otf *.woff *.woff2 *.json);;ทุกไฟล์ (*)'
FONT_LIKE = {'.ttf', '.otf', '.woff', '.woff2', '.json'}
MAX_UNDO = 50
MAX_RECENT = 10


class ScanThread(QThread):
    progress = Signal(int)
    done = Signal(object)

    def __init__(self, roots: list[str], prefix: str, skip_dirs: list[str], parent=None):
        super().__init__(parent)
        self.roots, self.prefix, self.skip_dirs = roots, prefix, skip_dirs
        self._cancel = False

    def run(self):
        usage = scanner.scan(self.roots, self.prefix, skip_dirs=tuple(self.skip_dirs),
                             progress=lambda n, _p: self.progress.emit(n), cancel=lambda: self._cancel)
        self.done.emit(usage)

    def cancel(self):
        self._cancel = True


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.qs = QSettings(APP_ID, 'gui')
        self.project: Project | None = None
        self.settings = S.ProjectSettings()
        self.modified = False
        self.undo_stack: list[dict] = []
        self.redo_stack: list[dict] = []
        self.scan_thread: ScanThread | None = None
        self.setWindowIcon(QIcon.fromTheme(APP_ID, QIcon(str(APP_ICON_FILE))))
        self.setAcceptDrops(True)
        self.resize(1180, 760)

        self.model = IconModel(self)
        self.proxy = IconFilter(self)
        self.proxy.setSourceModel(self.model)
        self.view = QListView()
        self.view.setViewMode(QListView.ViewMode.IconMode)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setMovement(QListView.Movement.Static)
        self.view.setUniformItemSizes(True)
        self.view.setWordWrap(True)
        self.view.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.view.setIconSize(QSize(self.model.thumb, self.model.thumb))
        self.view.setGridSize(thumb_grid(self.model.thumb))
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setModel(self.proxy)
        self.view.setItemDelegate(IconDelegate(self.view))
        self.view.selectionModel().selectionChanged.connect(self.show_selection)

        self.details = DetailsPanel()
        self.details.names_edited.connect(self.edit_names)
        self.details.tags_edited.connect(self.edit_tags)
        self.details.hit_activated.connect(self.open_hit)
        self.details.edit_requested.connect(self.edit_glyph)
        self.view.doubleClicked.connect(lambda index: self.edit_glyph(self.model.icons[self.proxy.mapToSource(index).row()].code))

        splitter = QSplitter()
        splitter.addWidget(self.view)
        splitter.addWidget(self.details)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([800, 380])
        self.stack = QStackedWidget()
        self.welcome = self._welcome_page()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(splitter)
        self.setCentralWidget(self.stack)

        self._build_actions()
        self._build_menus()
        self._build_toolbar()
        self._build_statusbar()
        geometry = self.qs.value('geometry')
        if geometry:
            self.restoreGeometry(geometry)
        self.update_ui()

    # ------------------------------------------------------------ โครงหน้าจอ

    def _action(self, text: str, slot, shortcut=None, icon: str = '', tip: str = '') -> QAction:
        act = QAction(QIcon.fromTheme(icon) if icon else QIcon(), text, self)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        if tip:
            act.setToolTip(tip)
            act.setStatusTip(tip)
        act.triggered.connect(slot)
        return act

    def _build_actions(self):
        self.act_new = self._action('สร้างชุดใหม่…', self.new_project, QKeySequence.StandardKey.New, 'document-new')
        self.act_open = self._action('เปิด…', self.open_dialog, QKeySequence.StandardKey.Open, 'document-open')
        self.act_save = self._action('บันทึก', self.save, QKeySequence.StandardKey.Save, 'document-save')
        self.act_save_as = self._action('บันทึกเป็น…', self.save_as, QKeySequence.StandardKey.SaveAs,
                                        'document-save-as')
        self.act_quit = self._action('ออก', self.close, QKeySequence.StandardKey.Quit, 'application-exit')
        self.act_undo = self._action('ย้อนกลับ', self.undo, QKeySequence.StandardKey.Undo, 'edit-undo')
        self.act_redo = self._action('ทำซ้ำ', self.redo, QKeySequence.StandardKey.Redo, 'edit-redo')
        self.act_import = self._action('นำเข้าไฟล์…', self.import_dialog, 'Ctrl+I', 'list-add',
                                       'นำเข้า SVG, zip, ฟอนต์ หรือ selection.json (ลากไฟล์มาวางก็ได้)')
        self.act_import_dir = self._action('นำเข้าโฟลเดอร์…', self.import_folder_dialog, 'Ctrl+Shift+I',
                                           'folder-open')
        self.act_delete = self._action('ลบ', self.delete_selected, QKeySequence.StandardKey.Delete, 'edit-delete')
        self.act_edit_glyph = self._action('แก้รูป…', lambda: self.edit_glyph(), 'Ctrl+E', 'draw-bezier-curves',
                                           'เปิดตัวแก้รูปของไอคอนที่เลือก (ดับเบิลคลิกไอคอนก็ได้)')
        self.act_new_icon = self._action('วาดไอคอนใหม่…', self.new_icon, 'Ctrl+Shift+N', 'draw-freehand')
        self.act_duplicate = self._action('ทำสำเนา', self.duplicate_selected, 'Ctrl+D', 'edit-copy',
                                          'ทำสำเนาไอคอนที่เลือกเป็นไอคอนใหม่ (codepoint ใหม่) ไว้แก้เป็นแบบอื่น')
        self.act_select_all = self._action('เลือกทั้งหมด', lambda: self.view.selectAll(),
                                           QKeySequence.StandardKey.SelectAll)
        self.act_find = self._action('ค้นหา', lambda: self.search.setFocus(), QKeySequence.StandardKey.Find)
        self.act_scan = self._action('สแกนการใช้งาน', self.start_scan, 'F5', 'system-search',
                                     'หาว่าไอคอนแต่ละตัวถูกใช้ที่ไหนในโฟลเดอร์ที่ตั้งไว้')
        self.act_unknown = self._action('คลาสที่ไม่มีในชุด…', self.show_unknown)
        self.act_preview = self._action('เปิดหน้า preview ในเบราว์เซอร์', self.open_preview, 'Ctrl+P',
                                        'document-print-preview')
        self.act_build = self._action('Build', self.build_font, 'Ctrl+B', 'system-run',
                                      'สร้าง WOFF2 + TTF + CSS ลงโฟลเดอร์ผลลัพธ์')
        self.act_verify = self._action('ตรวจเทียบของเดิม', self.verify_font, 'Ctrl+T', 'dialog-ok',
                                       'build แล้วเทียบกับฟอนต์และ CSS ชุดเดิม (ต้องผ่านก่อนนำไปใช้)')
        self.act_settings = self._action('ตั้งค่าชุดไอคอน…', self.open_settings, 'Ctrl+,', 'preferences-system')
        self.act_menu_entry = self._action('เพิ่มในเมนูโปรแกรม', self.install_menu_entry)
        self.act_ai_settings = self._action('ตั้งค่า AI (OpenRouter)…', self.ai_settings)
        self.act_ai_suggest = self._action('แนะนำชื่อและคำค้น…', self.ai_suggest, 'Ctrl+Shift+K', '',
                                           'ให้ AI ดูภาพไอคอนที่เลือก แล้วเสนอคำค้นไทย/อังกฤษและชื่อเรียกแทน')
        self.act_ai_generate = self._action('สร้างไอคอนด้วย AI…', self.ai_generate, 'Ctrl+Shift+G', '',
                                            'อธิบายเป็นข้อความ ให้ AI วาดหลายแบบ แล้วเลือกเพิ่มเป็นไอคอนใหม่')
        self.act_about = self._action('เกี่ยวกับ', self.about)
        self.project_actions = [self.act_save, self.act_save_as, self.act_import, self.act_import_dir, self.act_new_icon,
                                self.act_scan, self.act_preview, self.act_build, self.act_verify,
                                self.act_settings, self.act_select_all, self.act_find, self.act_ai_generate]

    def _build_menus(self):
        bar = self.menuBar()
        m = bar.addMenu('ไฟล์')
        m.addActions([self.act_new, self.act_open])
        self.recent_menu = m.addMenu('เปิดล่าสุด')
        m.addSeparator()
        m.addActions([self.act_save, self.act_save_as])
        m.addSeparator()
        m.addAction(self.act_quit)
        m = bar.addMenu('แก้ไข')
        m.addActions([self.act_undo, self.act_redo])
        m.addSeparator()
        m.addActions([self.act_import, self.act_import_dir, self.act_delete])
        m.addSeparator()
        m.addActions([self.act_edit_glyph, self.act_new_icon, self.act_duplicate])
        m.addSeparator()
        m.addActions([self.act_select_all, self.act_find])
        m = bar.addMenu('เครื่องมือ')
        m.addActions([self.act_scan, self.act_unknown])
        m.addSeparator()
        m.addActions([self.act_build, self.act_verify, self.act_preview])
        m.addSeparator()
        m.addAction(self.act_settings)
        m = bar.addMenu('AI')
        m.addActions([self.act_ai_suggest, self.act_ai_generate])
        m.addSeparator()
        m.addAction(self.act_ai_settings)
        m = bar.addMenu('ช่วยเหลือ')
        m.addActions([self.act_menu_entry, self.act_about])
        self.refresh_recent_menu()

    def _build_toolbar(self):
        tb = QToolBar('เครื่องมือ')
        tb.setObjectName('main-toolbar')
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.setMovable(False)
        tb.addActions([self.act_open, self.act_save])
        tb.addSeparator()
        tb.addActions([self.act_import, self.act_edit_glyph, self.act_new_icon, self.act_delete, self.act_undo])
        tb.addSeparator()
        tb.addActions([self.act_scan, self.act_build, self.act_verify])
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(spacer)
        self.filter_mode = QComboBox()
        self.filter_mode.addItems(['ทุกไอคอน', 'ไม่พบที่ใช้', 'มีที่ใช้'])
        self.filter_mode.setToolTip('กรองตามผลสแกนการใช้งาน (F5)')
        self.filter_mode.currentIndexChanged.connect(lambda i: self.proxy.set_mode(IconFilter.MODES[i]))
        tb.addWidget(self.filter_mode)
        self.search = QLineEdit()
        self.search.setPlaceholderText('ค้นหาชื่อ แท็ก หรือ codepoint')
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(260)
        self.search.textChanged.connect(self.proxy.set_text)
        tb.addWidget(self.search)
        self.addToolBar(tb)

    def _build_statusbar(self):
        sb = self.statusBar()
        self.status_info = QLabel()
        sb.addWidget(self.status_info, 1)
        self.scan_progress = QProgressBar()
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFixedWidth(220)
        self.scan_progress.setFormat('สแกน %v ไฟล์')
        self.scan_progress.setTextVisible(True)
        self.scan_progress.hide()
        self.scan_cancel = QPushButton('หยุด')
        self.scan_cancel.clicked.connect(self.cancel_scan)
        self.scan_cancel.hide()
        sb.addPermanentWidget(self.scan_progress)
        sb.addPermanentWidget(self.scan_cancel)

    def _welcome_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(48, 40, 48, 40)
        title = QLabel('<h1>Vector Font</h1><p>สร้างและแก้ไขฟอนต์ไอคอน — เปิดชุดไอคอน (selection.json) '
                       'หรือสร้างชุดใหม่ แล้วลากไฟล์ SVG / ฟอนต์มาวางเพื่อนำเข้า</p>')
        title.setWordWrap(True)
        layout.addWidget(title)
        row = QHBoxLayout()
        for text, slot in (('เปิดชุดไอคอน…', self.open_dialog), ('สร้างชุดใหม่…', self.new_project)):
            btn = QPushButton(text)
            btn.clicked.connect(slot)
            row.addWidget(btn)
        if NOWJS_SELECTION.is_file():
            btn = QPushButton('เปิด icomoon ของ Now.js')
            btn.setToolTip(str(NOWJS_SELECTION))
            btn.clicked.connect(lambda: self.open_file(NOWJS_SELECTION))
            row.addWidget(btn)
        row.addStretch()
        layout.addLayout(row)
        layout.addWidget(QLabel('<b>เปิดล่าสุด</b>'))
        self.recent_list = QListWidget()
        self.recent_list.itemActivated.connect(lambda item: self.open_file(Path(item.text())))
        layout.addWidget(self.recent_list)
        return page

    # ------------------------------------------------------------ สถานะ

    def update_ui(self):
        has = self.project is not None
        self.stack.setCurrentIndex(1 if has else 0)
        for act in self.project_actions:
            act.setEnabled(has)
        self.act_undo.setEnabled(bool(self.undo_stack))
        self.act_redo.setEnabled(bool(self.redo_stack))
        selected = len(self.selected_icons()) if has else 0
        self.act_delete.setEnabled(selected > 0)
        self.act_duplicate.setEnabled(selected > 0)
        self.act_edit_glyph.setEnabled(selected == 1)
        self.act_ai_suggest.setEnabled(selected > 0)
        self.act_unknown.setEnabled(self.model.usage is not None)
        self.filter_mode.setEnabled(self.model.usage is not None)
        self.search.setEnabled(has)
        if not has:
            self.setWindowTitle('Vector Font')
            self.status_info.setText('')
            return
        name = str(self.project.path) if self.project.path else 'ชุดใหม่ (ยังไม่บันทึก)'
        self.setWindowTitle(f'{"*" if self.modified else ""}{name} — Vector Font')
        info = (f'{self.project.family} · {len(self.model.icons)} ไอคอน · คลาส {self.project.prefix}…'
                + (' · <b>ยังไม่บันทึก</b>' if self.modified else ''))
        usage = self.model.usage
        if usage is not None:
            unused = sum(1 for i in self.model.icons if usage.count(i.names, i.code) == 0)
            info += f' · สแกน {usage.files:,} ไฟล์: ไม่พบที่ใช้ {unused} ไอคอน'
        self.status_info.setText(info)

    def selected_icons(self):
        rows = sorted(self.proxy.mapToSource(i).row() for i in self.view.selectionModel().selectedIndexes())
        return [self.model.icons[r] for r in rows if 0 <= r < len(self.model.icons)]

    def show_selection(self, *_):
        self.details.show_icons(self.project, self.selected_icons(), self.model.usage)
        self.update_ui()

    def select_codes(self, codes: set[int]):
        sel = self.view.selectionModel()
        sel.clearSelection()
        first = None
        for row, icon in enumerate(self.model.icons):
            if icon.code in codes:
                index = self.proxy.mapFromSource(self.model.index(row))
                if index.isValid():
                    sel.select(index, QItemSelectionModel.SelectionFlag.Select)
                    first = first or index
        if first is not None:
            self.view.scrollTo(first)
        self.show_selection()

    # ------------------------------------------------------------ ไฟล์

    def set_project(self, project: Project | None, modified: bool = False):
        self.cancel_scan()
        self.project = project
        self.modified = modified
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.model.set_project(project)
        self.settings = S.load(self.qs, project.path, project) if project else S.ProjectSettings()
        self.search.clear()
        self.filter_mode.setCurrentIndex(0)
        self.show_selection()

    def maybe_save(self) -> bool:
        if not self.modified or self.project is None:
            return True
        ans = QMessageBox.question(self, 'ยังไม่บันทึก', 'บันทึกการแก้ไขก่อนไหม',
                                   QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                                   | QMessageBox.StandardButton.Cancel)
        if ans == QMessageBox.StandardButton.Save:
            return self.save()
        return ans == QMessageBox.StandardButton.Discard

    def open_dialog(self):
        start = str(self.project.path.parent) if self.project and self.project.path else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, 'เปิดชุดไอคอน', start, 'selection.json (*.json)')
        if path:
            self.open_file(Path(path))

    def open_file(self, path: Path) -> bool:
        if not self.maybe_save():
            return False
        try:
            project = Project.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.critical(self, 'เปิดไม่ได้', f'{path}\n\n{e}')
            return False
        self.set_project(project)
        self.add_recent(path)
        issues = project.validate()
        if issues:
            QMessageBox.warning(self, 'ต้นฉบับมีปัญหา', 'build ไม่ได้จนกว่าจะแก้:\n\n' + '\n'.join(issues[:30]))
        return True

    def new_project(self):
        if not self.maybe_save():
            return
        dlg = NewProjectDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        family, prefix = dlg.values()
        project = Project.new('icons')
        try:
            project.set_family(family)
            project.set_prefix(prefix)
        except ValueError as e:
            QMessageBox.warning(self, 'สร้างไม่ได้', str(e))
            return
        self.set_project(project, modified=True)

    def save(self) -> bool:
        if self.project is None:
            return False
        if self.project.path is None:
            return self.save_as()
        return self._write(self.project.path)

    def save_as(self) -> bool:
        if self.project is None:
            return False
        start = str(self.project.path or Path.home() / f'{build.file_stem(self.project)}.json')
        path, _ = QFileDialog.getSaveFileName(self, 'บันทึกชุดไอคอน', start, 'selection.json (*.json)')
        if not path:
            return False
        return self._write(Path(path))

    def _write(self, path: Path) -> bool:
        try:
            self.project.save(path)
        except OSError as e:
            QMessageBox.critical(self, 'บันทึกไม่ได้', f'{path}\n\n{e}')
            return False
        S.save(self.qs, path, self.settings)
        self.modified = False
        self.add_recent(path)
        note = ' — ฟอนต์บนเว็บยังเป็นชุดเดิมจนกว่าจะ build แล้วนำไปใช้' if '/now.js/' in str(path) else ''
        self.statusBar().showMessage(f'บันทึก {path}{note}', 8000)
        self.update_ui()
        return True

    def add_recent(self, path: Path):
        recent = [str(path.resolve())] + [p for p in self.recent() if p != str(path.resolve())]
        self.qs.setValue('recent', json.dumps(recent[:MAX_RECENT]))
        self.qs.setValue('last', str(path.resolve()))
        self.refresh_recent_menu()

    def recent(self) -> list[str]:
        try:
            return [p for p in json.loads(self.qs.value('recent') or '[]') if isinstance(p, str)]
        except ValueError:
            return []

    def refresh_recent_menu(self):
        self.recent_menu.clear()
        self.recent_list.clear()
        for p in self.recent():
            if Path(p).is_file():
                self.recent_menu.addAction(p, lambda p=p: self.open_file(Path(p)))
                self.recent_list.addItem(p)
        self.recent_menu.setEnabled(not self.recent_menu.isEmpty())

    # ------------------------------------------------------------ แก้ไข (ย้อนกลับได้)

    def checkpoint(self):
        self.undo_stack.append(copy.deepcopy(self.project.raw))
        del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()

    def changed(self, reload: bool = True):
        self.modified = True
        if reload:
            keep = {i.code for i in self.selected_icons()}
            self.model.reload()
            self.select_codes(keep)
        self.update_ui()

    def _swap(self, source: list[dict], target: list[dict]):
        if not source or self.project is None:
            return
        target.append(self.project.raw)
        self.project.raw = source.pop()
        self.changed()

    def undo(self):
        self._swap(self.undo_stack, self.redo_stack)

    def redo(self):
        self._swap(self.redo_stack, self.undo_stack)

    def edit_names(self, code: int, names: list[str]):
        icon = self.project.find(code)
        if icon is None or names == icon.names:
            return
        dropped = [n for n in icon.names if n not in names]
        if dropped:
            usage = self.model.usage
            if usage is None:
                why = 'ยังไม่ได้สแกนการใช้งาน (F5) — ถ้ามีหน้าเว็บใช้ชื่อนี้อยู่ ไอคอนจะไม่แสดง'
            else:
                used = {n: usage.counts[n] for n in dropped if usage.counts[n]}
                why = ('ไม่พบที่ใช้' if not used else
                       'มีที่ใช้อยู่: ' + ', '.join(f'{self.project.prefix}{n} ({c} ที่)' for n, c in used.items()))
            ans = QMessageBox.question(
                self, 'เอาชื่อเดิมออก',
                f'ชื่อ {", ".join(self.project.prefix + n for n in dropped)} จะหายไป\n{why}\n\n'
                'ถ้าแค่อยากได้ชื่อใหม่ ให้เพิ่มต่อท้ายเป็นชื่อเรียกแทน แล้วเก็บชื่อเดิมไว้\n\nเอาออกจริงไหม')
            if ans != QMessageBox.StandardButton.Yes:
                self.show_selection()
                return
        before = copy.deepcopy(self.project.raw)
        try:
            self.project.set_names(code, names)
        except ValueError as e:
            QMessageBox.warning(self, 'ตั้งชื่อไม่ได้', str(e))
            self.show_selection()
            return
        self.undo_stack.append(before)
        del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()
        self.model.refresh_code(code)
        self.changed(reload=False)
        self.show_selection()

    def edit_tags(self, code: int, tags: list[str]):
        icon = self.project.find(code)
        if icon is None or tags == icon.tags:
            return
        self.checkpoint()
        self.project.set_tags(code, tags)
        self.changed(reload=False)

    # ------------------------------------------------------------ แก้รูป / วาดใหม่ / ทำสำเนา

    def _commit(self, before: dict) -> None:
        """เก็บสถานะก่อนแก้ไว้ย้อนกลับ หลังแก้ project สำเร็จแล้ว"""
        self.undo_stack.append(before)
        del self.undo_stack[:-MAX_UNDO]
        self.redo_stack.clear()

    def edit_glyph(self, code: int | None = None):
        if self.project is None:
            return
        icons = self.selected_icons() if code is None else [self.project.find(code)]
        if len(icons) != 1 or icons[0] is None:
            return
        icon = icons[0]
        from .editor import GlyphEditor
        dlg = GlyphEditor(self, self.project, icon, f'แก้รูป — {self.project.prefix}{icon.name}', self.model.icons)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.dirty:
            return
        before = copy.deepcopy(self.project.raw)
        try:
            self.project.set_glyph(icon.code, dlg.result_paths, dlg.result_width)
        except ValueError as e:
            self.project.raw = before
            QMessageBox.warning(self, 'ใช้รูปไม่ได้', str(e))
            return
        self._commit(before)
        self.model.refresh_code(icon.code)
        self.changed(reload=False)
        self.show_selection()

    def new_icon(self):
        if self.project is None:
            return
        name, ok = QInputDialog.getText(self, 'วาดไอคอนใหม่', 'ชื่อคลาส (ไม่ต้องใส่คำนำหน้า)', text='new-icon')
        name = name.strip()
        if not ok or not name:
            return
        if not CLASS_NAME.match(name):
            QMessageBox.warning(self, 'ชื่อไม่ถูกต้อง', 'ชื่อคลาสใช้ได้แค่ A-Z a-z 0-9 _ -')
            return
        from .editor import GlyphEditor
        dlg = GlyphEditor(self, self.project, None, f'วาดไอคอนใหม่ — {self.project.prefix}{name}', self.model.icons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._add_items([IconData(name=name, paths=dlg.result_paths, width=dlg.result_width,
                                  tags=[name], source='วาดในโปรแกรม')])

    def duplicate_selected(self):
        icons = self.selected_icons()
        if not icons:
            return
        self._add_items([IconData(name=f'{i.name}-copy', paths=list(i.paths), width=i.width, grid=i.grid,
                                  tags=list(i.tags), source=f'สำเนาของ {i.name}') for i in icons])

    def _add_items(self, items: list[IconData]):
        before = copy.deepcopy(self.project.raw)
        added = self.project.add_icons(items)
        issues = self.project.validate()
        if issues:
            self.project.raw = before
            QMessageBox.critical(self, 'เพิ่มไม่ได้', '\n'.join(issues[:30]))
            return
        self._commit(before)
        self.modified = True
        self.model.reload()
        self.search.clear()
        self.filter_mode.setCurrentIndex(0)
        self.select_codes({icon.code for icon, _ in added})
        notes = [n for _, ns in added for n in ns]
        self.statusBar().showMessage(f'เพิ่ม {len(added)} ไอคอน' + (f' — {"; ".join(notes)}' if notes else ''), 8000)

    # ------------------------------------------------------------ AI (OpenRouter)

    def ai_settings(self) -> bool:
        from .ai_dialogs import AiSettingsDialog
        dlg = AiSettingsDialog(self, ai.load_config())
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return False
        cfg = dlg.values()
        try:
            path = ai.save_config(cfg)
        except OSError as e:
            QMessageBox.critical(self, 'บันทึกไม่ได้', str(e))
            return False
        self.statusBar().showMessage(f'บันทึกค่าตั้ง AI ที่ {path}', 6000)
        return cfg.ready

    def ai_client(self):
        cfg = ai.load_config()
        if not cfg.ready:
            QMessageBox.information(self, 'AI', 'ตั้งค่า API key และโมเดลของ OpenRouter ก่อน')
            if not self.ai_settings():
                return None
            cfg = ai.load_config()
        try:
            return ai.OpenRouter.from_config(cfg)
        except ai.AiError as e:
            QMessageBox.warning(self, 'AI', str(e))
            return None

    def ai_suggest(self):
        icons = self.selected_icons()
        if self.project is None or not icons:
            return
        client = self.ai_client()
        if client is None:
            return
        requests = -(-len(icons) // ai.BATCH)
        warn = '' if ai.load_config().vision else '\n\nโมเดลที่ตั้งไว้อาจดูภาพไม่ได้ (เลือกจากรายชื่อที่ "ดูภาพได้")'
        if (len(icons) > ai.BATCH or warn) and QMessageBox.question(
                self, 'AI แนะนำชื่อและคำค้น',
                f'ส่งภาพ {len(icons)} ไอคอนไปที่ OpenRouter ({requests} คำขอ) — คิดค่าใช้จ่ายตามบัญชี{warn}\n\nทำต่อไหม'
        ) != QMessageBox.StandardButton.Yes:
            return
        from .ai_dialogs import SuggestDialog
        dlg = SuggestDialog(self, self.project, icons, client, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.apply_suggestions(dlg.chosen())

    def apply_suggestions(self, chosen: list[tuple[int, list[str], str | None]]):
        """เพิ่มคำค้นเข้าแท็ก และชื่อเรียกแทน (ไม่ลบชื่อเดิม) — ย้อนกลับได้ในครั้งเดียว"""
        before = copy.deepcopy(self.project.raw)
        skipped = []
        for code, tags, alias in chosen:
            icon = self.project.find(code)
            if icon is None:
                continue
            if tags:
                have = {t.lower() for t in icon.tags}
                self.project.set_tags(code, icon.tags + [t for t in tags if t.lower() not in have])
            if alias:
                try:
                    self.project.set_names(code, icon.names + [alias])
                except ValueError as e:
                    skipped.append(f'{self.project.prefix}{alias}: {e}')
        if self.project.raw == before:
            return
        self._commit(before)
        self.modified = True
        self.model.reload()
        self.select_codes({code for code, _, _ in chosen})
        self.statusBar().showMessage(f'ใช้คำแนะนำของ AI กับ {len(chosen)} ไอคอน (ย้อนกลับได้)', 8000)
        if skipped:
            QMessageBox.information(self, 'ชื่อเรียกแทนที่ไม่ได้เพิ่ม', '\n'.join(skipped))

    def ai_examples(self) -> list:
        """ตัวอย่างสไตล์: ไอคอนที่เลือก หรือไอคอนขนาด path ปานกลางในชุด 4 ตัว"""
        chosen = self.selected_icons()
        if chosen:
            return chosen[:5]
        icons = sorted(self.model.icons, key=lambda i: sum(len(d) for d in i.paths))
        middle = [i for i in icons if 300 <= sum(len(d) for d in i.paths) <= ai.MAX_EXAMPLE_PATH]
        return middle[::max(1, len(middle) // 4)][:4]

    def ai_generate(self):
        if self.project is None:
            return
        client = self.ai_client()
        if client is None:
            return
        from .ai_dialogs import GenerateDialog
        dlg = GenerateDialog(self, self.project, self.ai_examples(), client, self)
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.selected() is None:
            return
        self._add_items([dlg.selected().icon])
        if dlg.edit_after and len(self.selected_icons()) == 1:
            self.edit_glyph(self.selected_icons()[0].code)

    def delete_selected(self):
        icons = self.selected_icons()
        if not icons:
            return
        usage = self.model.usage
        text = f'ลบ {len(icons)} ไอคอน: ' + ', '.join(i.name for i in icons[:12]) + (' …' if len(icons) > 12 else '')
        if usage is None:
            text += '\n\nยังไม่ได้สแกนการใช้งาน (F5) — ถ้ามีหน้าเว็บใช้อยู่ ไอคอนจะไม่แสดง'
        else:
            used = [(i, usage.count(i.names, i.code)) for i in icons if usage.count(i.names, i.code)]
            if used:
                text += '\n\nมีที่ใช้อยู่:\n' + '\n'.join(f'  {i.name}: {c} ที่' for i, c in used[:12])
        text += '\n\ncodepoint ที่ลบจะไม่ถูกแจกให้ไอคอนใหม่'
        if QMessageBox.question(self, 'ลบไอคอน', text) != QMessageBox.StandardButton.Yes:
            return
        self.checkpoint()
        self.project.remove({i.code for i in icons})
        self.changed()

    # ------------------------------------------------------------ นำเข้า

    def import_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, 'นำเข้าไอคอน', self.qs.value('import_dir', str(Path.home())),
                                                IMPORT_FILTER)
        if paths:
            self.qs.setValue('import_dir', str(Path(paths[0]).parent))
            self.import_paths([Path(p) for p in paths])

    def import_folder_dialog(self):
        path = QFileDialog.getExistingDirectory(self, 'นำเข้า SVG ทั้งโฟลเดอร์',
                                                self.qs.value('import_dir', str(Path.home())))
        if path:
            self.qs.setValue('import_dir', path)
            self.import_paths([Path(path)])

    def import_paths(self, paths: list[Path]):
        if self.project is None:
            return
        try:
            from .importer import import_sources
        except ImportError as e:
            QMessageBox.critical(self, 'นำเข้าไม่ได้', f'ขาดไลบรารี ({e.name}) — ติดตั้งด้วย install.sh')
            return
        keep_codes, names_css = False, []
        if any(p.suffix.lower() in FONT_LIKE for p in paths):
            dlg = ImportOptionsDialog(self, keep_codes=not self.model.icons)
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            keep_codes, names_css = dlg.values()
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = import_sources(paths, self.project.height, names_css)
            before = copy.deepcopy(self.project.raw)
            added = self.project.add_icons(result.icons, keep_codes=keep_codes)
            issues = self.project.validate()
        finally:
            QApplication.restoreOverrideCursor()
        if issues:
            self.project.raw = before
            QMessageBox.critical(self, 'นำเข้าไม่ได้', '\n'.join(issues[:30]))
            return
        if added:
            self.undo_stack.append(before)
            del self.undo_stack[:-MAX_UNDO]
            self.redo_stack.clear()
            self.modified = True
            self.model.reload()
            self.search.clear()
            self.filter_mode.setCurrentIndex(0)
            self.select_codes({icon.code for icon, _ in added})
        lines = [f'· {n}' for n in result.notes]
        for icon, notes in added:
            lines.append(f'+ {", ".join(icon.names)}  \\{icon.code:x}')
            lines += [f'    ! {n}' for n in notes]
        lines += [f'x {e}' for e in result.errors]
        summary = f'เพิ่ม {len(added)} ไอคอน' + (f', นำเข้าไม่ได้ {len(result.errors)} รายการ' if result.errors else '')
        if result.errors or any(notes for _, notes in added) or not added:
            ReportDialog(self, summary, '\n'.join(lines) or summary).exec()
        else:
            self.statusBar().showMessage(summary, 8000)
        self.update_ui()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and all(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [Path(u.toLocalFile()) for u in event.mimeData().urls()]
        if self.project is None and len(paths) == 1 and paths[0].suffix.lower() == '.json':
            self.open_file(paths[0])
        elif self.project is not None:
            self.import_paths(paths)
        event.acceptProposedAction()

    # ------------------------------------------------------------ สแกน

    def start_scan(self):
        if self.project is None:
            return
        roots = [r for r in self.settings.scan_roots if Path(r).is_dir()]
        if not roots:
            QMessageBox.information(self, 'สแกนการใช้งาน', 'ตั้งโฟลเดอร์ที่จะสแกนก่อน')
            self.open_settings()
            return
        self.cancel_scan()
        self.scan_thread = ScanThread(roots, self.project.prefix, self.settings.skip_dirs, self)
        self.scan_thread.progress.connect(self.scan_progress.setValue)
        self.scan_thread.done.connect(self.scan_done)
        self.scan_progress.setRange(0, 0)
        self.scan_progress.show()
        self.scan_cancel.show()
        self.statusBar().showMessage('กำลังสแกน ' + ', '.join(roots))
        self.scan_thread.start()

    def cancel_scan(self):
        if self.scan_thread is not None:
            self.scan_thread.cancel()
            self.scan_thread.wait()
            self.scan_thread = None
        self.scan_progress.hide()
        self.scan_cancel.hide()

    def scan_done(self, usage: scanner.Usage):
        if self.sender() is not self.scan_thread:
            return          # ผลของการสแกนที่ถูกยกเลิก
        self.scan_thread.wait()
        self.scan_thread = None
        self.scan_progress.hide()
        self.scan_cancel.hide()
        if usage.cancelled:
            self.statusBar().showMessage('หยุดสแกนแล้ว', 5000)
            return
        if usage.prefix != self.project.prefix:
            return
        self.model.set_usage(usage)
        self.statusBar().showMessage(f'สแกนเสร็จ {usage.files:,} ไฟล์'
                                     + (f' (ไม่นับหน้ารวมไอคอน {len(usage.catalogs)} ไฟล์)' if usage.catalogs else ''),
                                     8000)
        self.show_selection()

    def show_unknown(self):
        usage = self.model.usage
        if usage is None or self.project is None:
            return
        known = {n for i in self.model.icons for n in i.names}
        defined = set()
        if self.settings.ref_css and Path(self.settings.ref_css).is_file():
            for rule in css.parse(Path(self.settings.ref_css).read_text(encoding='utf-8')):
                if rule.content is not None:
                    defined |= {css.class_of(s, self.project.prefix) for s in rule.selectors} - {None}
        unknown = usage.unknown(known)
        in_css = [(n, c) for n, c in unknown if n in defined]
        missing = [(n, c) for n, c in unknown if n not in defined]
        p = self.project.prefix
        lines = [f'คลาสที่ขึ้นต้นด้วย {p} ที่พบในไฟล์ แต่ไม่มีในชุดไอคอน', '']
        if in_css:
            lines += [f'มีใน {Path(self.settings.ref_css).name} (ชื่อเรียกแทน / ไอคอนตัวอักษรที่เขียนมือ) — {len(in_css)}:']
            lines += [f'  {p}{n}  ({c} ที่)' for n, c in in_css] + ['']
        lines += [f'ไม่มีทั้งในชุดและใน CSS — ไอคอนที่หาย หรือคลาสอื่นที่ชื่อขึ้นต้นเหมือนกัน — {len(missing)}:']
        lines += [f'  {p}{n}  ({c} ที่)  เช่น {usage.relative(usage.hits[n][0].path)}:{usage.hits[n][0].line}'
                  for n, c in missing]
        if usage.partial:
            lines += ['', 'ชื่อที่ประกอบในโค้ด (ส่วนต้น):'] + [f'  {p}{n}…  ({c} ที่)' for n, c in usage.partial.most_common()]
        if usage.catalogs:
            lines += ['', f'หน้ารวมไอคอนที่ไม่นับ ({len(usage.catalogs)} ไฟล์):']
            lines += [f'  {usage.relative(c)}' for c in usage.catalogs]
        ReportDialog(self, 'คลาสที่ไม่มีในชุด', '\n'.join(lines)).exec()

    # ------------------------------------------------------------ build / ตรวจ / preview

    def build_font(self):
        if not self._check_valid():
            return
        out = Path(self.settings.output_dir or S.DATA_DIR / 'output' / build.file_stem(self.project))
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            result = build.build(self.project, self.settings.font_url)
            files = build.write(result, self.project, out)
        except (OSError, ValueError) as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, 'Build ไม่ได้', str(e))
            return
        QApplication.restoreOverrideCursor()
        text = '\n'.join(f'{f}  ({f.stat().st_size:,} ไบต์)' for f in files)
        text += f'\n\nversion (cache-bust): {result.version}'
        text += '\n\nไฟล์อยู่ในโฟลเดอร์ผลลัพธ์เท่านั้น — การนำไปใช้กับโปรเจ็คจริงเป็นขั้นตอนแยก ควรตรวจเทียบของเดิม (Ctrl+T) ก่อน'
        ReportDialog(self, 'Build เสร็จ', text, folder=out).exec()

    def verify_font(self):
        if not self._check_valid():
            return
        s = self.settings
        if not s.ref_font or not Path(s.ref_font).is_file():
            QMessageBox.information(self, 'ตรวจเทียบของเดิม', 'ตั้งค่าฟอนต์เดิมที่ใช้เทียบก่อน')
            self.open_settings()
            return
        from .verify import verify
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            ttf = build.build(self.project, s.font_url).ttf
            uses = [u for u in s.uses_css if Path(u).is_file()]
            report = verify(self.project, ttf, s.ref_font, s.ref_css if Path(s.ref_css).is_file() else None, uses)
        except (OSError, ValueError) as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, 'ตรวจไม่ได้', str(e))
            return
        QApplication.restoreOverrideCursor()
        ReportDialog(self, 'ผลตรวจเทียบของเดิม', report.render(), ok=report.ok).exec()

    def _check_valid(self) -> bool:
        if self.project is None:
            return False
        issues = self.project.validate()
        if issues:
            QMessageBox.warning(self, 'ต้นฉบับมีปัญหา', '\n'.join(issues[:30]))
        return not issues

    def open_preview(self):
        if self.project is None:
            return
        out = S.DATA_DIR / 'preview' / f'{build.file_stem(self.project)}.html'
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(preview.render(self.project), encoding='utf-8')
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(out)))

    def open_settings(self):
        if self.project is None:
            return
        dlg = SettingsDialog(self, self.project, self.settings)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        family, prefix, settings = dlg.values()
        if family != self.project.family or prefix != self.project.prefix:
            if prefix != self.project.prefix and QMessageBox.question(
                    self, 'เปลี่ยนคำนำหน้าคลาส',
                    f'คลาสทุกตัวจะเปลี่ยนจาก {self.project.prefix}… เป็น {prefix}…\n'
                    'หน้าเว็บที่ใช้ชื่อเดิมจะไม่มีไอคอน — เปลี่ยนจริงไหม') != QMessageBox.StandardButton.Yes:
                return
            before = copy.deepcopy(self.project.raw)
            try:
                self.project.set_family(family)
                self.project.set_prefix(prefix)
            except ValueError as e:
                self.project.raw = before
                QMessageBox.warning(self, 'ตั้งค่าไม่ได้', str(e))
                return
            self.undo_stack.append(before)
            self.redo_stack.clear()
            if self.model.usage is not None and self.model.usage.prefix != prefix:
                self.model.set_usage(None)
            self.changed()
        self.settings = settings
        if self.project.path is not None:
            S.save(self.qs, self.project.path, settings)
        self.update_ui()

    # ------------------------------------------------------------ อื่น ๆ

    def open_hit(self, hit):
        if hit is None:
            return
        editor = shutil.which('code')
        if editor:
            QProcess.startDetached(editor, ['-g', f'{hit.path}:{hit.line}'])
        else:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(hit.path)))

    def install_menu_entry(self):
        from .desktop_entry import install
        try:
            path = install()
        except OSError as e:
            QMessageBox.critical(self, 'เพิ่มในเมนูไม่ได้', str(e))
            return
        QMessageBox.information(self, 'เพิ่มในเมนูโปรแกรม', f'เพิ่มแล้ว: {path}')

    def about(self):
        QMessageBox.about(self, 'Vector Font',
                          f'<b>Vector Font</b> {__version__}<br>สร้างและแก้ไขฟอนต์ไอคอน<br><br>'
                          'ต้นฉบับ: selection.json (IcoMoon) · ผลลัพธ์: WOFF2 + TTF + CSS')

    def closeEvent(self, event):
        if not self.maybe_save():
            event.ignore()
            return
        self.cancel_scan()
        self.qs.setValue('geometry', self.saveGeometry())
        event.accept()


def apply_dark_palette(app: QApplication):
    pal = QPalette()
    for role, col in ((QPalette.ColorRole.Window, '#202226'), (QPalette.ColorRole.WindowText, '#e8e8e8'),
                      (QPalette.ColorRole.Base, '#17181b'), (QPalette.ColorRole.AlternateBase, '#26282d'),
                      (QPalette.ColorRole.Text, '#e8e8e8'), (QPalette.ColorRole.Button, '#2c2f35'),
                      (QPalette.ColorRole.ButtonText, '#e8e8e8'), (QPalette.ColorRole.Highlight, '#2f6fb5'),
                      (QPalette.ColorRole.HighlightedText, '#ffffff'), (QPalette.ColorRole.ToolTipBase, '#2c2f35'),
                      (QPalette.ColorRole.ToolTipText, '#e8e8e8'), (QPalette.ColorRole.PlaceholderText, '#8a8f98'),
                      (QPalette.ColorRole.Mid, '#4a4e57')):
        pal.setColor(role, QColor(col))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor('#6b6f78'))
    app.setPalette(pal)


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setDesktopFileName(APP_ID)
    app.setStyle('Fusion')
    apply_dark_palette(app)
    app.setWindowIcon(QIcon.fromTheme(APP_ID, QIcon(str(APP_ICON_FILE))))
    win = MainWindow()
    args = app.arguments()[1:]
    target = Path(args[0]) if args else Path(win.qs.value('last') or '')
    if str(target) not in ('', '.') and target.is_file():
        win.open_file(target)
    win.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
