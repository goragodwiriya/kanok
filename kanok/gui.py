"""หน้าต่างหลัก Kanok — จัดการชุดไอคอน: ดู ค้นหา นำเข้า ลบ เปลี่ยนชื่อ สแกนการใช้งาน build และตรวจ

kanok [selection.json] หรือ python -m kanok.gui [selection.json]   (ปกติเปิดจากเมนูโปรแกรม)

- แก้ได้เฉพาะชื่อคลาสและแท็ก codepoint ของไอคอนเดิมแก้ไม่ได้
- การแก้ทุกครั้งย้อนกลับได้ (Ctrl+Z) และยังไม่ลงไฟล์จนกว่าจะบันทึก
- build เขียนลงโฟลเดอร์ผลลัพธ์ของโปรแกรม ไม่แตะโปรเจ็คที่ใช้ฟอนต์ — การนำไปใช้จริงเป็นขั้นตอนแยก
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QProcess, QSettings, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QGuiApplication, QIcon, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QButtonGroup, QDialog, QFileDialog, QFrame,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListView, QListWidget, QListWidgetItem,
                               QMainWindow, QMenu, QProgressBar, QPushButton, QScrollArea, QSlider, QSplitter,
                               QStackedWidget, QToolButton, QVBoxLayout, QWidget)

from . import __version__, ai, build, css, desktop_entry, msg, paths, preview, scanner, theme
from . import settings as S
from .dialogs import ImportOptionsDialog, NewProjectDialog, ReportDialog, SettingsDialog
from .project import CLASS_NAME, IconData, Project
from .theme import styled
from .widgets import DetailsPanel, IconDelegate, IconFilter, IconModel, thumb_grid

APP_ID = paths.APP
APP_DIR = Path(__file__).resolve().parent.parent
APP_ICON_FILE = APP_DIR / 'assets' / 'icon.svg'
IMPORT_FILTER = ('ไอคอน ฟอนต์ และภาพ (*.svg *.zip *.ttf *.otf *.woff *.woff2 *.json *.png *.jpg *.jpeg *.webp);;'
                 'ทุกไฟล์ (*)')
IMAGE_LIKE = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif'}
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
        self.setWindowIcon(QIcon.fromTheme(paths.DESKTOP_ID, QIcon(str(APP_ICON_FILE))))
        self.setAcceptDrops(True)
        self.resize(1280, 820)

        self.model = IconModel(self)
        self.model.thumb = int(self.qs.value('thumb', 40))
        self.proxy = IconFilter(self)
        self.proxy.setSourceModel(self.model)
        self.view = QListView()
        self.view.setViewMode(QListView.ViewMode.IconMode)
        self.view.setResizeMode(QListView.ResizeMode.Adjust)
        self.view.setMovement(QListView.Movement.Static)
        self.view.setUniformItemSizes(True)
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.view.setMouseTracking(True)
        self.view.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.view.setModel(self.proxy)
        self.view.setItemDelegate(IconDelegate(self.view))
        self.view.selectionModel().selectionChanged.connect(self.show_selection)
        self.view.doubleClicked.connect(
            lambda index: self.edit_glyph(self.model.icons[self.proxy.mapToSource(index).row()].code))

        self.details = DetailsPanel()
        self.details.names_edited.connect(self.edit_names)
        self.details.tags_edited.connect(self.edit_tags)
        self.details.hit_activated.connect(self.open_hit)
        self.details.edit_requested.connect(self.edit_glyph)
        self.details.pixel_requested.connect(lambda code: self.pixel_icon(code))

        self._build_actions()
        self._build_overflow_menu()

        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._header())
        self.stack = QStackedWidget()
        self.welcome = self._welcome_page()
        self.stack.addWidget(self.welcome)
        self.stack.addWidget(self._workspace())
        outer.addWidget(self.stack, 1)
        self.setCentralWidget(central)
        self._build_statusbar()
        self._apply_thumb(self.model.thumb)
        self.refresh_recent_menu()
        geometry = self.qs.value('geometry')
        if geometry:
            self.restoreGeometry(geometry)
        hints = QGuiApplication.styleHints()
        if hasattr(hints, 'colorSchemeChanged'):
            hints.colorSchemeChanged.connect(self._system_scheme_changed)
        self.update_ui()

    # ------------------------------------------------------------ โครงหน้าจอ

    def _action(self, text: str, slot, shortcut=None, icon: str = '', tip: str = '') -> QAction:
        act = QAction(text, self)
        if icon:
            theme.bind(act, icon)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        keys = act.shortcut().toString(QKeySequence.SequenceFormat.NativeText)
        act.setToolTip((tip or text.rstrip('…')) + (f'  ({keys})' if keys else ''))
        act.triggered.connect(slot)
        self.addAction(act)          # คีย์ลัดทำงานได้โดยไม่ต้องมีแถบเมนู
        return act

    def _build_actions(self):
        self.act_new = self._action('สร้างชุดใหม่…', self.new_project, QKeySequence.StandardKey.New, 'file-plus-2')
        self.act_open = self._action('เปิด…', self.open_dialog, QKeySequence.StandardKey.Open, 'folder-open')
        self.act_save = self._action('บันทึก', self.save, QKeySequence.StandardKey.Save, 'save')
        self.act_save_as = self._action('บันทึกเป็น…', self.save_as, QKeySequence.StandardKey.SaveAs)
        self.act_quit = self._action('ออก', self.close, QKeySequence.StandardKey.Quit)
        self.act_undo = self._action('ย้อนกลับ', self.undo, QKeySequence.StandardKey.Undo, 'undo-2')
        self.act_redo = self._action('ทำซ้ำ', self.redo, QKeySequence.StandardKey.Redo, 'redo-2')
        self.act_import = self._action('นำเข้าไฟล์…', self.import_dialog, 'Ctrl+I', 'import',
                                       'นำเข้า SVG, zip, ฟอนต์ หรือ selection.json (ลากไฟล์มาวางก็ได้)')
        self.act_import_dir = self._action('นำเข้าโฟลเดอร์…', self.import_folder_dialog, 'Ctrl+Shift+I', 'folder')
        self.act_delete = self._action('ลบ', self.delete_selected, QKeySequence.StandardKey.Delete, 'trash-2',
                                       'ลบไอคอนที่เลือก')
        self.act_edit_glyph = self._action('แก้รูป…', lambda: self.edit_glyph(), 'Ctrl+E', 'pen-tool',
                                           'แก้รูปไอคอนที่เลือก (ดับเบิลคลิกไอคอนก็ได้)')
        self.act_new_icon = self._action('วาดไอคอนใหม่…', self.new_icon, 'Ctrl+Shift+N', 'shapes')
        self.act_pixel_new = self._action('วาดแบบพิกเซล…', lambda: self.pixel_icon(new=True), 'Ctrl+Shift+P',
                                          'grid-3x3', 'วาดไอคอนใหม่เป็นช่อง ๆ แบบภาพพิกเซล แล้วแปลงเป็นเส้นให้เอง')
        self.act_pixel_edit = self._action('แก้แบบพิกเซล…', lambda: self.pixel_icon(), 'Ctrl+Shift+E',
                                           'grid-3x3', 'แก้ไอคอนที่เลือกเป็นช่อง ๆ แบบภาพพิกเซล')
        self.act_compare = self._action('เปรียบเทียบรูป…', lambda: self.compare_icons(), 'Ctrl+Shift+C', 'git-compare',
                                        'เทียบขนาด ตำแหน่ง และการซ้อนทับของไอคอนสองรูป หรือทั้งชุดกับฟอนต์อื่น\n'
                                        '(เลือกไอคอนสองตัวก่อนเปิด = เทียบสองตัวนั้น)')
        self.act_trace = self._action('แปลงภาพเป็นไอคอน…', lambda: self.trace_image(), 'Ctrl+Shift+T', 'image-plus',
                                      'แปลงภาพ (โลโก้ PNG/JPG หรือภาพในคลิปบอร์ด) เป็นไอคอนเส้น')
        self.act_export = self._action('ส่งออกเป็นภาพ (SVG PNG ICO)…', self.export_images, 'Ctrl+Shift+X', 'image-down',
                                       'ส่งออกไอคอนที่เลือก (หรือทั้งชุด) เป็นไฟล์ SVG, PNG หลายขนาด หรือ ICO')
        self.act_duplicate = self._action('ทำสำเนา', self.duplicate_selected, 'Ctrl+D', 'copy',
                                          'ทำสำเนาไอคอนที่เลือกเป็นไอคอนใหม่ (codepoint ใหม่)')
        self.act_select_all = self._action('เลือกทั้งหมด', lambda: self.view.selectAll(),
                                           QKeySequence.StandardKey.SelectAll)
        self.act_find = self._action('ค้นหา', lambda: self.search.setFocus(), QKeySequence.StandardKey.Find, 'search')
        self.act_scan = self._action('สแกนการใช้งาน', self.start_scan, 'F5', 'scan-search',
                                     'หาว่าไอคอนแต่ละตัวถูกใช้ที่ไหนในโฟลเดอร์ที่ตั้งไว้')
        self.act_unknown = self._action('คลาสที่ไม่มีในชุด…', self.show_unknown, icon='hash')
        self.act_preview = self._action('ดูในเบราว์เซอร์', self.open_preview, 'Ctrl+P', 'eye',
                                        'เปิดหน้า preview ของทั้งชุดในเบราว์เซอร์')
        self.act_build = self._action('Build', self.build_font, 'Ctrl+B', 'hammer',
                                      'สร้าง WOFF2 + TTF + CSS ลงโฟลเดอร์ผลลัพธ์')
        self.act_verify = self._action('ตรวจเทียบของเดิม', self.verify_font, 'Ctrl+T', 'badge-check',
                                       'build แล้วเทียบกับฟอนต์และ CSS ชุดเดิม (ต้องผ่านก่อนนำไปใช้)')
        self.act_deploy = self._action('นำไปใช้กับโปรเจ็ค…', self.deploy_font, icon='upload',
                                       tip='ตรวจเทียบของเดิม แล้วเขียนฟอนต์ + แทนช่วงที่สร้างอัตโนมัติใน CSS ของโปรเจ็ค')
        self.act_settings = self._action('ตั้งค่าชุดไอคอน…', self.open_settings, 'Ctrl+,', 'settings-2')
        self.act_menu_entry = self._action('เพิ่มในเมนูโปรแกรม', self.install_menu_entry, icon='layout-grid')
        self.act_menu_entry.setVisible(not desktop_entry.packaged())     # แพ็กเกจ .deb มีรายการในเมนูแล้ว
        self.act_ai_settings = self._action('ตั้งค่า AI (OpenRouter)…', self.ai_settings, icon='settings-2')
        self.act_ai_suggest = self._action('แนะนำชื่อและคำค้น…', self.ai_suggest, 'Ctrl+Shift+K', 'tags',
                                           'ให้ AI ดูภาพไอคอนที่เลือก แล้วเสนอคำค้นไทย/อังกฤษและชื่อเรียกแทน')
        self.act_ai_generate = self._action('สร้างไอคอนด้วย AI…', self.ai_generate, 'Ctrl+Shift+G', 'wand-sparkles',
                                            'อธิบายเป็นข้อความ ให้ AI วาดหลายแบบ แล้วเลือกเพิ่มเป็นไอคอนใหม่')
        self.act_about = self._action('เกี่ยวกับ', self.about, icon='info')
        self.project_actions = [self.act_save, self.act_save_as, self.act_import, self.act_import_dir, self.act_new_icon,
                                self.act_trace, self.act_pixel_new, self.act_compare, self.act_export,
                                self.act_scan, self.act_preview, self.act_build, self.act_verify, self.act_deploy,
                                self.act_settings, self.act_select_all, self.act_find, self.act_ai_generate]
        self.theme_group = QActionGroup(self)
        self.theme_actions = {}
        for mode, text, icon_name in (('system', 'ตามระบบ', 'monitor'), ('light', 'สว่าง', 'sun'),
                                      ('dark', 'มืด', 'moon')):
            act = QAction(text, self)
            act.setCheckable(True)
            theme.bind(act, icon_name)
            act.triggered.connect(lambda _=False, m=mode: self.set_theme(m))
            self.theme_group.addAction(act)
            self.theme_actions[mode] = act
        self.theme_actions.get(self.qs.value('theme', 'system'), self.theme_actions['system']).setChecked(True)

    def _build_overflow_menu(self):
        m = self.overflow = QMenu(self)
        m.addActions([self.act_new, self.act_open])
        self.recent_menu = m.addMenu('เปิดล่าสุด')
        theme.bind(self.recent_menu.menuAction(), 'history')
        m.addActions([self.act_save, self.act_save_as])
        m.addSeparator()
        m.addActions([self.act_import, self.act_import_dir, self.act_trace, self.act_new_icon, self.act_pixel_new,
                      self.act_pixel_edit, self.act_duplicate])
        m.addSeparator()
        m.addActions([self.act_compare, self.act_export, self.act_scan, self.act_unknown, self.act_preview,
                      self.act_verify, self.act_build, self.act_deploy])
        m.addSeparator()
        m.addAction(self.act_settings)
        themes = m.addMenu('ธีม')
        theme.bind(themes.menuAction(), 'palette')
        themes.addActions(list(self.theme_actions.values()))
        m.addSeparator()
        m.addActions([self.act_menu_entry, self.act_about])
        m.addSeparator()
        m.addAction(self.act_quit)
        self.ai_menu = QMenu(self)
        self.ai_menu.addActions([self.act_ai_generate, self.act_ai_suggest])
        self.ai_menu.addSeparator()
        self.ai_menu.addAction(self.act_ai_settings)

    def _tool(self, act: QAction) -> QToolButton:
        btn = QToolButton()
        btn.setDefaultAction(act)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        btn.setIconSize(QSize(20, 20))
        btn.setAutoRaise(True)
        return btn

    def _push(self, act: QAction, icon_name: str, primary: bool = False) -> QPushButton:
        """ปุ่มใหญ่ผูกกับ action — ใช้ได้/ไม่ได้ตาม action"""
        btn = QPushButton(act.text().rstrip('…'))
        theme.bind(btn, icon_name, 'on_accent' if primary else None)
        btn.setIconSize(QSize(18, 18))
        btn.setToolTip(act.toolTip())
        btn.clicked.connect(act.trigger)
        act.changed.connect(lambda: btn.setEnabled(act.isEnabled()))
        styled(btn, primary=primary)
        return btn

    @staticmethod
    def _divider() -> QFrame:
        return styled(QFrame(), divider=True)

    def _header(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName('Header')
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 10, 12, 10)
        row.setSpacing(4)
        logo = QLabel()
        logo.setPixmap(QIcon(str(APP_ICON_FILE)).pixmap(QSize(34, 34), self.devicePixelRatioF()))
        row.addWidget(logo)
        row.addSpacing(8)
        names = QVBoxLayout()
        names.setSpacing(0)
        self.title_label = styled(QLabel('Kanok'), role='title')
        self.subtitle_label = styled(QLabel(), role='caption')
        names.addWidget(self.title_label)
        names.addWidget(self.subtitle_label)
        row.addLayout(names)
        row.addStretch(1)
        self.header_tools = []
        for group in ((self.act_import, self.act_trace, self.act_new_icon, self.act_pixel_new, self.act_edit_glyph,
                       self.act_duplicate, self.act_export, self.act_delete),
                      (self.act_undo, self.act_redo),
                      (self.act_compare, self.act_scan, self.act_preview, self.act_verify)):
            for act in group:
                btn = self._tool(act)
                self.header_tools.append(btn)
                row.addWidget(btn)
            divider = self._divider()
            self.header_tools.append(divider)
            row.addWidget(divider)
        ai_btn = styled(QToolButton(), textbtn=True)
        ai_btn.setText('AI')
        theme.bind(ai_btn, 'sparkles', 'accent')
        ai_btn.setIconSize(QSize(18, 18))
        ai_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        ai_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        ai_btn.setMenu(self.ai_menu)
        ai_btn.setToolTip('AI ผ่าน OpenRouter: สร้างไอคอนจากข้อความ แนะนำชื่อและคำค้น')
        self.ai_button = ai_btn
        row.addWidget(ai_btn)
        row.addSpacing(8)
        self.save_button = self._push(self.act_save, 'save')
        self.build_button = self._push(self.act_build, 'hammer', primary=True)
        row.addWidget(self.save_button)
        row.addSpacing(6)
        row.addWidget(self.build_button)
        more = QToolButton()
        theme.bind(more, 'ellipsis')
        more.setIconSize(QSize(20, 20))
        more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        more.setMenu(self.overflow)
        more.setToolTip('เมนู')
        row.addSpacing(4)
        row.addWidget(more)
        return bar

    def _workspace(self) -> QWidget:
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 10)
        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)

        grid_card = styled(QFrame(), card=True)
        grid_layout = QVBoxLayout(grid_card)
        grid_layout.setContentsMargins(14, 12, 8, 8)
        grid_layout.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.search = styled(QLineEdit(), search=True)
        self.search.setPlaceholderText('ค้นหาชื่อ แท็ก หรือ codepoint')
        self.search.setClearButtonEnabled(True)
        self.search.addAction(theme.bind(QAction(self.search), 'search', 'faint'),
                              QLineEdit.ActionPosition.LeadingPosition)
        self.search.setMinimumWidth(290)
        self.search.setMaximumWidth(380)
        self.search.textChanged.connect(self.proxy.set_text)
        top.addWidget(self.search, 1)
        self.filter_group = QButtonGroup(self)
        self.filter_group.setExclusive(True)
        self.filter_chips = {}
        for mode, text in (('all', 'ทุกไอคอน'), ('unused', 'ไม่พบที่ใช้'), ('used', 'มีที่ใช้')):
            chip = styled(QToolButton(), chip=True)
            chip.setText(text)
            chip.setCheckable(True)
            chip.clicked.connect(lambda _=False, m=mode: self.set_filter(m))
            self.filter_group.addButton(chip)
            self.filter_chips[mode] = chip
            top.addWidget(chip)
        self.filter_chips['all'].setChecked(True)
        top.addStretch(1)
        small = QLabel()
        small.setPixmap(theme.icon('zoom-out', 'faint').pixmap(16, 16))
        self.thumb_slider = QSlider(Qt.Orientation.Horizontal)
        self.thumb_slider.setRange(24, 72)
        self.thumb_slider.setSingleStep(4)
        self.thumb_slider.setPageStep(8)
        self.thumb_slider.setValue(self.model.thumb)
        self.thumb_slider.setFixedWidth(110)
        self.thumb_slider.setToolTip('ขนาดไอคอนในตาราง')
        self.thumb_slider.valueChanged.connect(self._apply_thumb)
        big = QLabel()
        big.setPixmap(theme.icon('zoom-in', 'faint').pixmap(16, 16))
        for w in (small, self.thumb_slider, big):
            top.addWidget(w)
        grid_layout.addLayout(top)
        grid_layout.addWidget(self.view, 1)

        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setWidget(self.details)
        side.setMinimumWidth(350)
        side.setFrameShape(QFrame.Shape.NoFrame)

        splitter.addWidget(grid_card)
        splitter.addWidget(side)
        splitter.setStretchFactor(0, 1)
        splitter.setSizes([860, 390])
        layout.addWidget(splitter)
        return page

    def _apply_thumb(self, value: int):
        value = int(value)
        self.model.thumb = value
        self.view.setIconSize(QSize(value, value))
        self.view.setGridSize(thumb_grid(value))
        self.model.reload_pixmaps()
        self.qs.setValue('thumb', value)

    def _build_statusbar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.status_info = QLabel()
        sb.addWidget(self.status_info, 1)
        self.scan_label = QLabel()
        self.scan_progress = QProgressBar()
        self.scan_progress.setRange(0, 0)
        self.scan_progress.setFixedWidth(160)
        self.scan_progress.valueChanged.connect(lambda n: self.scan_label.setText(f'สแกน {n:,} ไฟล์'))
        self.scan_cancel = styled(QPushButton('หยุด'), quiet=True)
        self.scan_cancel.clicked.connect(self.cancel_scan)
        for w in (self.scan_label, self.scan_progress, self.scan_cancel):
            w.hide()
            sb.addPermanentWidget(w)

    def _welcome_page(self) -> QWidget:
        page = QWidget()
        outer = QHBoxLayout(page)
        outer.addStretch(1)
        column = QVBoxLayout()
        column.setSpacing(14)
        column.addStretch(1)
        logo = QLabel()
        logo.setPixmap(QIcon(str(APP_ICON_FILE)).pixmap(QSize(72, 72), self.devicePixelRatioF()))
        column.addWidget(logo)
        column.addWidget(styled(QLabel('Kanok'), role='h1'))
        intro = styled(QLabel('สร้างและแก้ไขฟอนต์ไอคอน — เปิดชุดไอคอน (selection.json) หรือเริ่มชุดใหม่ '
                              'แล้วลาก SVG หรือฟอนต์มาวางเพื่อนำเข้า'), role='muted')
        intro.setWordWrap(True)
        column.addWidget(intro)
        column.addSpacing(6)
        cards = QHBoxLayout()
        cards.setSpacing(12)
        options = [('folder-open', 'เปิดชุดไอคอน', 'selection.json ที่มีอยู่', self.open_dialog),
                   ('file-plus-2', 'สร้างชุดใหม่', 'เริ่มจากชุดว่าง', self.new_project)]
        for icon_name, title, sub, slot in options:
            card = styled(QPushButton(f'  {title}\n  {sub}'), card=True)
            theme.bind(card, icon_name, 'accent')
            card.setIconSize(QSize(26, 26))
            card.setMinimumSize(220, 76)
            card.clicked.connect(slot)
            cards.addWidget(card)
        cards.addStretch(1)
        column.addLayout(cards)
        column.addSpacing(10)
        column.addWidget(styled(QLabel('เปิดล่าสุด'), role='h2'))
        self.recent_list = styled(QListWidget(), panel=True)
        self.recent_list.setIconSize(QSize(18, 18))
        self.recent_list.itemActivated.connect(
            lambda item: self.open_file(Path(item.data(Qt.ItemDataRole.UserRole))))
        column.addWidget(self.recent_list)
        self.recent_empty = styled(QLabel('ยังไม่มีชุดไอคอนที่เปิดล่าสุด'), role='muted')
        column.addWidget(self.recent_empty)
        column.addWidget(styled(QLabel('ลากไฟล์ .json มาวางที่หน้าต่างนี้เพื่อเปิดได้'), role='caption'))
        column.addStretch(2)
        box = QWidget()
        box.setLayout(column)
        box.setFixedWidth(760)
        outer.addWidget(box)
        outer.addStretch(1)
        return page

    # ------------------------------------------------------------ ธีม / ตัวกรอง

    def set_theme(self, mode: str):
        self.qs.setValue('theme', mode)
        self.theme_actions[mode].setChecked(True)
        theme.apply(QApplication.instance(), mode)
        self.model.reload_pixmaps()
        self.view.viewport().update()
        self.show_selection()

    def _system_scheme_changed(self, *_):
        if self.qs.value('theme', 'system') == 'system':
            self.set_theme('system')

    def set_filter(self, mode: str):
        self.filter_chips[mode].setChecked(True)
        self.proxy.set_mode(mode)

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
        self.act_pixel_edit.setEnabled(selected == 1)
        self.act_ai_suggest.setEnabled(selected > 0)
        self.act_unknown.setEnabled(self.model.usage is not None)
        for w in self.header_tools + [self.save_button, self.build_button, self.ai_button]:
            w.setVisible(has)
        self.save_button.setEnabled(has)
        self.build_button.setEnabled(has)
        usage = self.model.usage
        for mode, chip in self.filter_chips.items():
            chip.setEnabled(usage is not None or mode == 'all')
        if not has:
            self.setWindowTitle('Kanok')
            self.title_label.setText('Kanok')
            self.subtitle_label.setText('สร้างและแก้ไขฟอนต์ไอคอน')
            self.status_info.setText('')
            return
        path = self.project.path
        shown = str(path).replace(str(Path.home()), '~') if path else 'ชุดใหม่ ยังไม่บันทึก'
        self.setWindowTitle(f'{"● " if self.modified else ""}{self.project.family} — Kanok')
        self.title_label.setText(self.project.family + ('  ●' if self.modified else ''))
        self.title_label.setToolTip('ยังไม่บันทึก' if self.modified else '')
        self.subtitle_label.setText(shown)
        total = len(self.model.icons)
        self.filter_chips['all'].setText(f'ทุกไอคอน  {total}')
        if usage is not None:
            unused = sum(1 for i in self.model.icons if usage.count(i.names, i.code) == 0)
            self.filter_chips['unused'].setText(f'ไม่พบที่ใช้  {unused}')
            self.filter_chips['used'].setText(f'มีที่ใช้  {total - unused}')
            for mode in ('unused', 'used'):
                self.filter_chips[mode].setToolTip('')
        else:
            self.filter_chips['unused'].setText('ไม่พบที่ใช้')
            self.filter_chips['used'].setText('มีที่ใช้')
            for mode in ('unused', 'used'):
                self.filter_chips[mode].setToolTip('สแกนการใช้งานก่อน (F5)')
        info = [f'{total} ไอคอน', f'คลาส {self.project.prefix}…']
        if selected:
            info.append(f'เลือก {selected}')
        if usage is not None:
            info.append(f'สแกนแล้ว {usage.files:,} ไฟล์')
        if self.modified:
            info.append('ยังไม่บันทึก')
        self.status_info.setText('  ·  '.join(info))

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
        self.set_filter('all')
        self.show_selection()

    def maybe_save(self) -> bool:
        if not self.modified or self.project is None:
            return True
        ans = msg.ask_save(self)
        if ans == 'save':
            return self.save()
        return ans == 'discard'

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
            msg.error(self, 'เปิดไม่ได้', f'{path}\n\n{e}')
            return False
        self.set_project(project)
        self.add_recent(path)
        issues = project.validate()
        if issues:
            msg.warn(self, 'ต้นฉบับมีปัญหา', 'build ไม่ได้จนกว่าจะแก้:\n\n' + '\n'.join(issues[:30]))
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
            msg.warn(self, 'สร้างไม่ได้', str(e))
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
            msg.error(self, 'บันทึกไม่ได้', f'{path}\n\n{e}')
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
                folder = str(Path(p).parent).replace(str(Path.home()), '~')
                item = QListWidgetItem(theme.icon('folder', 'muted'), f'{Path(p).name}    {folder}')
                item.setData(Qt.ItemDataRole.UserRole, p)
                self.recent_list.addItem(item)
        self.recent_menu.setEnabled(not self.recent_menu.isEmpty())
        self.recent_list.setVisible(self.recent_list.count() > 0)
        self.recent_list.setFixedHeight(min(self.recent_list.count(), 6) * 38 + 12)
        self.recent_empty.setVisible(self.recent_list.count() == 0)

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
            if not msg.confirm(
                    self, 'เอาชื่อเดิมออก',
                    f'ชื่อ {", ".join(self.project.prefix + n for n in dropped)} จะหายไป\n{why}\n\n'
                    'ถ้าแค่อยากได้ชื่อใหม่ ให้เพิ่มต่อท้ายเป็นชื่อเรียกแทน แล้วเก็บชื่อเดิมไว้',
                    yes='เอาออก', danger=True):
                self.show_selection()
                return
        before = copy.deepcopy(self.project.raw)
        try:
            self.project.set_names(code, names)
        except ValueError as e:
            msg.warn(self, 'ตั้งชื่อไม่ได้', str(e))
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
        self.apply_glyph(icon.code, dlg.result_paths, dlg.result_width)

    def apply_glyph(self, code: int, paths: list[str], width: float | None = None) -> bool:
        """เปลี่ยนรูปไอคอน (ย้อนกลับได้) — ใช้ร่วมกันโดยตัวแก้รูป ตัววาดแบบพิกเซล และหน้าต่างเปรียบเทียบ"""
        icon = self.project.find(code) if self.project else None
        if icon is None:
            return False
        before = copy.deepcopy(self.project.raw)
        try:
            self.project.set_glyph(code, paths, icon.width if width is None else width)
        except ValueError as e:
            self.project.raw = before
            msg.warn(self, 'ใช้รูปไม่ได้', str(e))
            return False
        self._commit(before)
        self.model.refresh_code(code)
        self.changed(reload=False)
        self.show_selection()
        return True

    def _ask_new_name(self, title: str) -> str | None:
        name, ok = QInputDialog.getText(self, title, 'ชื่อคลาส (ไม่ต้องใส่คำนำหน้า)', text='new-icon')
        name = name.strip()
        if not ok or not name:
            return None
        if not CLASS_NAME.match(name):
            msg.warn(self, 'ชื่อไม่ถูกต้อง', 'ชื่อคลาสใช้ได้แค่ A-Z a-z 0-9 _ -')
            return None
        return name

    def new_icon(self):
        if self.project is None:
            return
        name = self._ask_new_name('วาดไอคอนใหม่')
        if name is None:
            return
        from .editor import GlyphEditor
        dlg = GlyphEditor(self, self.project, None, f'วาดไอคอนใหม่ — {self.project.prefix}{name}', self.model.icons)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self._add_items([IconData(name=name, paths=dlg.result_paths, width=dlg.result_width,
                                  tags=[name], source='วาดในโปรแกรม')])

    def pixel_icon(self, code: int | None = None, new: bool = False):
        """ตัววาดแบบพิกเซล — new = วาดไอคอนใหม่ ไม่งั้นแก้ไอคอน code (หรือที่เลือกอยู่)"""
        if self.project is None:
            return
        from .pixel_editor import PixelEditor
        if new:
            name = self._ask_new_name('วาดแบบพิกเซล')
            if name is None:
                return
            dlg = PixelEditor(self, self.project, None, f'วาดแบบพิกเซล — {self.project.prefix}{name}')
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            self._add_items([IconData(name=name, paths=dlg.result_paths, width=dlg.result_width,
                                      grid=dlg.result_grid, tags=[name], source='วาดแบบพิกเซล')])
            target = self.selected_icons()
            if dlg.edit_after and len(target) == 1:
                self.edit_glyph(target[0].code)
            return
        icons = self.selected_icons() if code is None else [self.project.find(code)]
        if len(icons) != 1 or icons[0] is None:
            return
        icon = icons[0]
        dlg = PixelEditor(self, self.project, icon, f'แก้แบบพิกเซล — {self.project.prefix}{icon.name}')
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        if self.apply_glyph(icon.code, dlg.result_paths, dlg.result_width) and dlg.edit_after:
            self.edit_glyph(icon.code)

    def compare_icons(self):
        if self.project is None:
            return
        try:
            import pathops  # noqa: F401
            from .compare_dialog import CompareDialog
        except ImportError as e:
            msg.error(self, 'เปรียบเทียบไม่ได้', f'ขาดไลบรารี ({e.name}) — ติดตั้งด้วย install.sh')
            return
        codes = [i.code for i in self.selected_icons()[:2]]
        dlg = CompareDialog(self, self.project, codes, self.settings.ref_font,
                            apply=lambda code, paths: self.apply_glyph(code, paths), undo=self.undo)
        dlg.exec()

    def export_images(self):
        if self.project is None:
            return
        from .export_dialog import ExportDialog
        dlg = ExportDialog(self, self.project, self.selected_icons(), self.qs)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.written:
            return
        names = [p.name for p in dlg.written]
        text = (f'เขียน {len(names)} ไฟล์ที่ {dlg.folder}\n\n' + '\n'.join(names[:40])
                + (f'\n… และอีก {len(names) - 40} ไฟล์' if len(names) > 40 else ''))
        ReportDialog(self, 'ส่งออกแล้ว', text, ok=True, folder=dlg.folder).exec()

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
            msg.error(self, 'เพิ่มไม่ได้', '\n'.join(issues[:30]))
            return
        self._commit(before)
        self.modified = True
        self.model.reload()
        self.search.clear()
        self.set_filter('all')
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
            msg.error(self, 'บันทึกไม่ได้', str(e))
            return False
        self.statusBar().showMessage(f'บันทึกค่าตั้ง AI ที่ {path}', 6000)
        return cfg.ready

    def ai_client(self):
        cfg = ai.load_config()
        if not cfg.ready:
            msg.info(self, 'AI', 'ตั้งค่า API key และโมเดลของ OpenRouter ก่อน')
            if not self.ai_settings():
                return None
            cfg = ai.load_config()
        if cfg.checked != cfg.model:
            # ค่าตั้งเก่าหรือพิมพ์รหัสโมเดลเอง: ดูคุณสมบัติจากรายชื่อจริงก่อน (ระดับการคิด, ดูภาพได้ไหม, ใช้กับ chat ได้ไหม)
            QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            try:
                cfg = ai.resolve_model(cfg)
                ai.save_config(cfg)
            except ai.AiError as e:
                QApplication.restoreOverrideCursor()
                if 'ไม่มีในรายชื่อ' in str(e):
                    msg.warn(self, 'AI', str(e))
                    return None if not self.ai_settings() else self.ai_client()
            except OSError:
                pass
            finally:
                if QApplication.overrideCursor() is not None:
                    QApplication.restoreOverrideCursor()
        try:
            return ai.OpenRouter.from_config(cfg)
        except ai.AiError as e:
            msg.warn(self, 'AI', str(e))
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
        if (len(icons) > ai.BATCH or warn) and not msg.confirm(
                self, 'AI แนะนำชื่อและคำค้น',
                f'ส่งภาพ {len(icons)} ไอคอนไปที่ OpenRouter ({requests} คำขอ) — คิดค่าใช้จ่ายตามบัญชี{warn}',
                yes='ส่ง'):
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
            msg.info(self, 'ชื่อเรียกแทนที่ไม่ได้เพิ่ม', '\n'.join(skipped))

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
        dlg = GenerateDialog(self, self.project, self.ai_examples(), client, self, ai.load_config())
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.selected() is None:
            return
        self._add_items([dlg.selected().icon])
        if dlg.edit_after and len(self.selected_icons()) == 1:
            self.edit_glyph(self.selected_icons()[0].code)

    def trace_image(self, path: Path | None = None):
        """หน้าต่างแปลงภาพเป็นไอคอน (ไม่ใช้ AI) — path = เปิดพร้อมภาพนี้"""
        if self.project is None:
            return
        try:
            from .trace_dialog import TraceDialog
            import vtracer  # noqa: F401
        except ImportError as e:
            msg.error(self, 'แปลงภาพไม่ได้', f'ขาดไลบรารี ({e.name}) — ติดตั้งด้วย install.sh')
            return
        data = None
        if path is not None:
            try:
                data = path.read_bytes()
            except OSError as e:
                msg.error(self, 'อ่านภาพไม่ได้', str(e))
                return
        from .project import slug
        dlg = TraceDialog(self, self.project, data, slug(path.stem) if path else '', str(path) if path else '')
        if dlg.exec() != QDialog.DialogCode.Accepted or dlg.icon is None:
            return
        self._add_items([dlg.icon])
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
        if not msg.confirm(self, 'ลบไอคอน', text, yes='ลบ', danger=True):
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
            msg.error(self, 'นำเข้าไม่ได้', f'ขาดไลบรารี ({e.name}) — ติดตั้งด้วย install.sh')
            return
        if len(paths) == 1 and paths[0].suffix.lower() in IMAGE_LIKE:
            self.trace_image(paths[0])       # ภาพเดียว: เปิดหน้าต่างแปลงภาพให้ปรับค่าเอง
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
            msg.error(self, 'นำเข้าไม่ได้', '\n'.join(issues[:30]))
            return
        if added:
            self.undo_stack.append(before)
            del self.undo_stack[:-MAX_UNDO]
            self.redo_stack.clear()
            self.modified = True
            self.model.reload()
            self.search.clear()
            self.set_filter('all')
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
            msg.info(self, 'สแกนการใช้งาน', 'ตั้งโฟลเดอร์ที่จะสแกนก่อน')
            self.open_settings()
            return
        self.cancel_scan()
        self.scan_thread = ScanThread(roots, self.project.prefix, self.settings.skip_dirs, self)
        self.scan_thread.progress.connect(self.scan_progress.setValue)
        self.scan_thread.done.connect(self.scan_done)
        self.scan_progress.setRange(0, 0)
        for w in (self.scan_label, self.scan_progress, self.scan_cancel):
            w.show()
        self.statusBar().showMessage('กำลังสแกน ' + ', '.join(roots))
        self.scan_thread.start()

    def cancel_scan(self):
        if self.scan_thread is not None:
            self.scan_thread.cancel()
            self.scan_thread.wait()
            self.scan_thread = None
        for w in (self.scan_label, self.scan_progress, self.scan_cancel):
            w.hide()

    def scan_done(self, usage: scanner.Usage):
        if self.sender() is not self.scan_thread:
            return          # ผลของการสแกนที่ถูกยกเลิก
        self.scan_thread.wait()
        self.scan_thread = None
        for w in (self.scan_label, self.scan_progress, self.scan_cancel):
            w.hide()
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
            msg.error(self, 'Build ไม่ได้', str(e))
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
            msg.info(self, 'ตรวจเทียบของเดิม', 'ตั้งค่าฟอนต์เดิมที่ใช้เทียบก่อน')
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
            msg.error(self, 'ตรวจไม่ได้', str(e))
            return
        QApplication.restoreOverrideCursor()
        ReportDialog(self, 'ผลตรวจเทียบของเดิม', report.render(), ok=report.ok).exec()

    def deploy_font(self):
        """นำไปใช้: CSS = 'CSS ที่กำหนดคลาส' ในค่าตั้ง · ฟอนต์ = โฟลเดอร์ของ 'ฟอนต์เดิม' · หน้าตัวอย่าง = 'หน้าตัวอย่างไอคอน'"""
        if not self._check_valid():
            return
        s = self.settings
        if not s.ref_css or not Path(s.ref_css).is_file():
            msg.info(self, 'นำไปใช้กับโปรเจ็ค', 'ตั้งค่า "CSS ที่กำหนดคลาส" ของโปรเจ็คก่อน')
            self.open_settings()
            return
        if self.modified or self.project.path is None:
            if not msg.confirm(self, 'นำไปใช้กับโปรเจ็ค', 'ต้องบันทึกชุดไอคอนก่อน ให้ selection.json ตรงกับฟอนต์ที่นำไปใช้',
                               yes='บันทึกแล้วทำต่อ') or not self.save():
                return
        from . import deploy
        fonts_dir = Path(s.ref_font).parent if s.ref_font else Path(s.ref_css).parent / 'fonts'
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            plan = deploy.plan(self.project, s.ref_css, fonts_dir, s.font_url,
                               [u for u in s.uses_css if Path(u).is_file()], s.demo_html or None)
        except (OSError, ValueError) as e:
            QApplication.restoreOverrideCursor()
            msg.error(self, 'นำไปใช้ไม่ได้', str(e))
            return
        QApplication.restoreOverrideCursor()
        if not plan.files:
            msg.info(self, 'นำไปใช้กับโปรเจ็ค', 'ฟอนต์และ CSS ของโปรเจ็คตรงกับชุดไอคอนอยู่แล้ว')
            return
        if not plan.ok:
            ReportDialog(self, 'ตรวจเทียบไม่ผ่าน — ไม่นำไปใช้', plan.report.render(), ok=False).exec()
            return
        summary = ''
        if plan.report is not None:
            r = plan.report
            summary = f'\n\nตรวจเทียบของเดิม: ผ่าน (error 0 · warn {r.count("warn")} · info {r.count("info")})'
        live = '\n\nโฟลเดอร์นี้อาจมี sftp watcher — ไฟล์จะขึ้นเว็บจริงทันที' if '/htdocs/' in str(s.ref_css) else ''
        if not msg.confirm(self, 'นำไปใช้กับโปรเจ็ค', plan.describe() + summary + live, yes='นำไปใช้'):
            return
        try:
            written = deploy.apply(plan)
        except (OSError, ValueError) as e:
            msg.error(self, 'นำไปใช้ไม่ได้', str(e))
            return
        text = '\n'.join(str(p) for p in written)
        if '/now.js/adminframework/' in str(s.ref_css):
            text += ('\n\nโปรเจ็คลูกยังเป็นฟอนต์เดิม — กระจายด้วย php install/cli-framework-sync.php --apply '
                     'ที่ adminframework (กระจายทุกอย่างใน Now/ ที่ต่างอยู่ รวมงานที่ยังไม่ commit)')
        ReportDialog(self, 'นำไปใช้แล้ว', text, ok=True).exec()

    def _check_valid(self) -> bool:
        if self.project is None:
            return False
        issues = self.project.validate()
        if issues:
            msg.warn(self, 'ต้นฉบับมีปัญหา', '\n'.join(issues[:30]))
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
            if prefix != self.project.prefix and not msg.confirm(
                    self, 'เปลี่ยนคำนำหน้าคลาส',
                    f'คลาสทุกตัวจะเปลี่ยนจาก {self.project.prefix}… เป็น {prefix}…\n'
                    'หน้าเว็บที่ใช้ชื่อเดิมจะไม่มีไอคอน', yes='เปลี่ยน', danger=True):
                return
            before = copy.deepcopy(self.project.raw)
            try:
                self.project.set_family(family)
                self.project.set_prefix(prefix)
            except ValueError as e:
                self.project.raw = before
                msg.warn(self, 'ตั้งค่าไม่ได้', str(e))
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
        try:
            path = desktop_entry.install()
        except OSError as e:
            msg.error(self, 'เพิ่มในเมนูไม่ได้', str(e))
            return
        msg.info(self, 'เพิ่มในเมนูโปรแกรม', f'เพิ่มแล้ว: {path}')

    def about(self):
        msg.info(self, 'Kanok',
                 f'Kanok {__version__}\nสร้างและแก้ไขฟอนต์ไอคอน\n\n'
                 'ต้นฉบับ: selection.json (IcoMoon) · ผลลัพธ์: WOFF2 + TTF + CSS\n'
                 'ฟอนต์ Sarabun/Kanit (SIL OFL) · ไอคอน Lucide (ISC)')

    def closeEvent(self, event):
        if not self.maybe_save():
            event.ignore()
            return
        self.cancel_scan()
        self.qs.setValue('geometry', self.saveGeometry())
        event.accept()


def main(files: list[str] | None = None) -> int:
    """files = ไฟล์ที่จะเปิด (ใช้ตัวแรก) — None อ่านจากบรรทัดคำสั่ง (python -m kanok.gui [selection.json])"""
    files = sys.argv[1:] if files is None else files
    paths.migrate()                                  # ค่าตั้ง/ข้อมูลจากชื่อเดิม (vector-font) ย้ายครั้งแรกที่เปิด
    os.environ.setdefault('RESOURCE_NAME', APP_ID)   # WM_CLASS = kanok ตรงกับ StartupWMClass ใน .desktop
    app = QApplication(sys.argv)
    app.setApplicationName(APP_ID)
    app.setDesktopFileName(paths.DESKTOP_ID)         # app_id บน Wayland = ชื่อไฟล์ .desktop
    theme.load_fonts()
    theme.apply(app, QSettings(APP_ID, 'gui').value('theme', 'system'))
    app.setWindowIcon(QIcon.fromTheme(paths.DESKTOP_ID, QIcon(str(APP_ICON_FILE))))
    win = MainWindow()
    target = Path(files[0]) if files else Path(win.qs.value('last') or '')
    if str(target) not in ('', '.') and target.is_file():
        win.open_file(target)
    win.show()
    return app.exec()


if __name__ == '__main__':
    sys.exit(main())
