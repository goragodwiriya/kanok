"""ธีมของโปรแกรม — สี ระยะ มุมโค้ง ฟอนต์ ไอคอน (สว่าง / มืด / ตามระบบ)

- ฟอนต์ Sarabun (เนื้อหา) + Kanit (หัวข้อ) ชุดเดียวกับเว็บ Now.js — SIL OFL 1.1 (assets/fonts/OFL-*.txt)
- ไอคอน Lucide (lucide-static 1.88.0, ISC — assets/icons/LICENSE) เป็นเส้น currentColor ย้อมสีตามธีมตอนโหลด
- ทุกหน้าจอใช้สีจาก tokens() เท่านั้น — เปลี่ยนธีมแล้วเรียก apply() ใหม่ (ไอคอนที่ลงทะเบียนด้วย bind() เปลี่ยนตาม)
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QObject, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QMenu

ASSETS = Path(__file__).resolve().parent.parent / 'assets'
CACHE = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'vector-font' / 'theme'
MODES = ('system', 'light', 'dark')
BODY_FONT, HEAD_FONT = 'Sarabun', 'Kanit'
BODY_SIZE = 10.5


@dataclass(frozen=True)
class Tokens:
    name: str
    bg: str             # พื้นหน้าต่าง
    surface: str        # การ์ด/แผง
    sunken: str         # ช่องกรอก ปุ่มตอนชี้ พื้นหลังภาพตัวอย่าง
    border: str
    strong: str         # เส้นขอบช่องกรอก
    text: str
    muted: str
    faint: str
    accent: str
    accent_hover: str
    accent_soft: str
    on_accent: str
    danger: str
    success: str
    warning: str
    canvas: str         # พื้นตัวแก้รูป
    grid: str
    tooltip_bg: str
    tooltip_text: str


LIGHT = Tokens('light', bg='#f3f4f7', surface='#ffffff', sunken='#eef0f4', border='#e3e6eb', strong='#cdd2da',
               text='#1c2230', muted='#5d6878', faint='#9ba3b0', accent='#2563eb', accent_hover='#1d4fd8',
               accent_soft='#e6eeff', on_accent='#ffffff', danger='#d92d20', success='#15803d',
               warning='#b45309', canvas='#fbfbfd', grid='#eceff4', tooltip_bg='#1c2230', tooltip_text='#f3f4f7')
DARK = Tokens('dark', bg='#101215', surface='#17191e', sunken='#1f2228', border='#272b33', strong='#363b45',
              text='#e6e8ed', muted='#a2a9b6', faint='#69707c', accent='#4f8cff', accent_hover='#6b9fff',
              accent_soft='#1a2741', on_accent='#ffffff', danger='#f87171', success='#4ade80',
              warning='#fbbf24', canvas='#0d0f12', grid='#1a1e25', tooltip_bg='#e6e8ed', tooltip_text='#101215')

_current: Tokens = LIGHT
_icons: dict[tuple, QIcon] = {}
_bound: list[tuple[object, str, str | None]] = []


def tokens() -> Tokens:
    return _current


def color(name: str) -> QColor:
    return QColor(getattr(_current, name))


# ------------------------------------------------------------ ฟอนต์

def load_fonts() -> None:
    for path in sorted((ASSETS / 'fonts').glob('*.ttf')):
        QFontDatabase.addApplicationFont(str(path))


def heading_font(point_size: float = 14, weight: QFont.Weight = QFont.Weight.Medium) -> QFont:
    f = QFont(HEAD_FONT)
    f.setPointSizeF(point_size)
    f.setWeight(weight)
    return f


# ------------------------------------------------------------ ไอคอน

def _svg(name: str, stroke: str, width: float = 1.75) -> bytes:
    text = (ASSETS / 'icons' / f'{name}.svg').read_text(encoding='utf-8')
    text = text.replace('currentColor', stroke).replace('stroke-width="2"', f'stroke-width="{width}"')
    return text.encode('utf-8')


def _pixmap(svg: bytes, size: int, dpr: float) -> QPixmap:
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg)).render(p, QRectF(0, 0, size, size))
    p.end()
    return pm


def icon(name: str, tone: str | None = None) -> QIcon:
    """ไอคอน Lucide ย้อมสีตามธีม — tone = ชื่อสีใน Tokens (ค่าเริ่มต้น text) ปิดใช้งาน = faint, เลือกอยู่ = accent"""
    key = (_current.name, name, tone)
    if key in _icons:
        return _icons[key]
    screen = QGuiApplication.primaryScreen()
    dpr = max(2.0, screen.devicePixelRatio() if screen else 1.0)
    base = getattr(_current, tone or 'text')
    result = QIcon()
    for size in (16, 18, 20, 24, 32):
        result.addPixmap(_pixmap(_svg(name, base), size, dpr), QIcon.Mode.Normal, QIcon.State.Off)
        result.addPixmap(_pixmap(_svg(name, _current.faint), size, dpr), QIcon.Mode.Disabled, QIcon.State.Off)
        result.addPixmap(_pixmap(_svg(name, _current.accent), size, dpr), QIcon.Mode.Normal, QIcon.State.On)
    _icons[key] = result
    return result


def bind(target, name: str, tone: str | None = None):
    """ตั้งไอคอนให้ QAction/ปุ่ม และจำไว้ เปลี่ยนธีมแล้วตั้งใหม่ให้เอง"""
    target.setIcon(icon(name, tone))
    _bound.append((target, name, tone))
    return target


def _svg_file(name: str, stroke: str, width: float = 2.5) -> str:
    """ไอคอนย้อมสีเป็นไฟล์ — stylesheet อ้าง image: url(...) ได้แต่ไฟล์"""
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f'{name}-{stroke.lstrip("#")}.svg'
    if not path.exists():
        path.write_bytes(_svg(name, stroke, width))
    return path.as_posix()


# ------------------------------------------------------------ ใช้ธีม

def resolve(mode: str) -> Tokens:
    if mode == 'dark':
        return DARK
    if mode == 'light':
        return LIGHT
    hints = QGuiApplication.styleHints()
    scheme = hints.colorScheme() if hasattr(hints, 'colorScheme') else Qt.ColorScheme.Unknown
    return DARK if scheme == Qt.ColorScheme.Dark else LIGHT


def palette(t: Tokens) -> QPalette:
    pal = QPalette()
    roles = {
        QPalette.ColorRole.Window: t.bg, QPalette.ColorRole.WindowText: t.text, QPalette.ColorRole.Base: t.surface,
        QPalette.ColorRole.AlternateBase: t.sunken, QPalette.ColorRole.Text: t.text, QPalette.ColorRole.Button: t.surface,
        QPalette.ColorRole.ButtonText: t.text, QPalette.ColorRole.Highlight: t.accent,
        QPalette.ColorRole.HighlightedText: t.on_accent, QPalette.ColorRole.ToolTipBase: t.tooltip_bg,
        QPalette.ColorRole.ToolTipText: t.tooltip_text, QPalette.ColorRole.PlaceholderText: t.faint,
        QPalette.ColorRole.Mid: t.strong, QPalette.ColorRole.Midlight: t.border, QPalette.ColorRole.Dark: t.strong,
        QPalette.ColorRole.Light: t.surface, QPalette.ColorRole.Link: t.accent,
    }
    for role, value in roles.items():
        pal.setColor(role, QColor(value))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText, QPalette.ColorRole.WindowText):
        pal.setColor(QPalette.ColorGroup.Disabled, role, QColor(t.faint))
    return pal


class _MenuPolisher(QObject):
    """เมนูทุกอันพื้นโปร่ง + ไม่มีกรอบระบบ — มุมโค้งของ stylesheet จึงไม่มีขอบเหลี่ยมโผล่"""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Polish and isinstance(obj, QMenu):
            obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
            obj.setWindowFlags(obj.windowFlags() | Qt.WindowType.FramelessWindowHint
                               | Qt.WindowType.NoDropShadowWindowHint)
        return False


_polisher: _MenuPolisher | None = None


def apply(app: QApplication, mode: str = 'system') -> Tokens:
    global _current, _polisher
    _current = resolve(mode)
    _icons.clear()
    app.setStyle('Fusion')
    app.setPalette(palette(_current))
    font = QFont(BODY_FONT)
    font.setPointSizeF(BODY_SIZE)
    app.setFont(font)
    app.setStyleSheet(stylesheet(_current))
    if _polisher is None:
        _polisher = _MenuPolisher(app)
        app.installEventFilter(_polisher)
    alive = []
    for target, name, tone in _bound:
        try:
            target.setIcon(icon(name, tone))
            alive.append((target, name, tone))
        except RuntimeError:         # วัตถุ Qt ถูกลบไปแล้ว
            continue
    _bound[:] = alive
    return _current


def stylesheet(t: Tokens) -> str:
    check = _svg_file('check', t.on_accent)
    down = _svg_file('chevron-down', t.muted)
    up = _svg_file('chevron-up', t.muted)
    return f'''
* {{ outline: none; }}
QWidget {{ color: {t.text}; }}
QMainWindow, QDialog, QStackedWidget {{ background: {t.bg}; }}
QToolTip {{ background: {t.tooltip_bg}; color: {t.tooltip_text}; border: none; border-radius: 6px; padding: 5px 8px; }}

QFrame#Header {{ background: {t.surface}; border-bottom: 1px solid {t.border}; }}
QFrame[card="true"] {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 14px; }}
QFrame[well="true"] {{ background: {t.sunken}; border: none; border-radius: 12px; }}
QFrame[divider="true"] {{ background: {t.border}; border: none; max-width: 1px; min-width: 1px; margin: 6px 4px; }}

QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-family: "{HEAD_FONT}"; font-size: 15pt; font-weight: 500; }}
QLabel[role="h1"] {{ font-family: "{HEAD_FONT}"; font-size: 24pt; font-weight: 500; }}
QLabel[role="h2"] {{ font-family: "{HEAD_FONT}"; font-size: 12.5pt; font-weight: 500; }}
QLabel[role="h3"] {{ font-weight: 600; color: {t.muted}; font-size: 9.5pt; }}
QLabel[role="muted"] {{ color: {t.muted}; }}
QLabel[role="caption"] {{ color: {t.faint}; font-size: 9.5pt; }}
QLabel[role="pill"] {{ background: {t.sunken}; color: {t.muted}; border-radius: 9px; padding: 1px 9px; font-size: 9.5pt; }}
QLabel[role="ok"] {{ background: {t.accent_soft}; color: {t.success}; border-radius: 9px; padding: 3px 10px; font-weight: 600; }}
QLabel[role="bad"] {{ background: {t.sunken}; color: {t.danger}; border-radius: 9px; padding: 3px 10px; font-weight: 600; }}
QLabel[role="code"] {{ font-family: monospace; color: {t.muted}; background: {t.sunken}; border-radius: 6px; padding: 2px 7px; }}

QToolButton {{ background: transparent; border: none; border-radius: 8px; padding: 6px; }}
QToolButton:hover {{ background: {t.sunken}; }}
QToolButton:pressed {{ background: {t.border}; }}
QToolButton:checked {{ background: {t.accent_soft}; color: {t.accent}; }}
QToolButton:disabled {{ color: {t.faint}; }}
QToolButton[textbtn="true"] {{ padding: 6px 10px; }}
QToolButton[chip="true"] {{ border: 1px solid {t.border}; border-radius: 15px; padding: 4px 12px; color: {t.muted}; }}
QToolButton[chip="true"]:checked {{ background: {t.accent_soft}; border-color: {t.accent}; color: {t.accent}; }}
QToolButton[chip="true"]:disabled {{ color: {t.faint}; border-color: {t.border}; }}
QToolButton::menu-indicator {{ image: none; width: 0; }}
QToolBar {{ background: transparent; border: none; spacing: 2px; }}
QToolBar::separator {{ background: {t.border}; width: 1px; margin: 6px 6px; }}

QPushButton {{ background: {t.surface}; border: 1px solid {t.strong}; border-radius: 9px; padding: 7px 14px; }}
QPushButton:hover {{ background: {t.sunken}; }}
QPushButton:pressed {{ background: {t.border}; }}
QPushButton:disabled {{ color: {t.faint}; border-color: {t.border}; }}
QPushButton[primary="true"] {{ background: {t.accent}; color: {t.on_accent}; border: 1px solid {t.accent}; font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: {t.accent_hover}; border-color: {t.accent_hover}; }}
QPushButton[primary="true"]:disabled {{ background: {t.strong}; border-color: {t.strong}; color: {t.surface}; }}
QPushButton[danger="true"] {{ background: {t.danger}; color: #ffffff; border: 1px solid {t.danger}; font-weight: 600; }}
QPushButton[danger="true"]:hover {{ background: {t.danger}; border-color: {t.text}; }}
QPushButton[quiet="true"] {{ background: transparent; border-color: transparent; color: {t.muted}; }}
QPushButton[quiet="true"]:hover {{ background: {t.sunken}; color: {t.text}; }}
QPushButton[card="true"] {{ text-align: left; padding: 16px 18px; border-radius: 14px; border: 1px solid {t.border};
    background: {t.surface}; font-size: 11pt; }}
QPushButton[card="true"]:hover {{ border-color: {t.accent}; background: {t.accent_soft}; }}

QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {{ background: {t.surface}; border: 1px solid {t.strong};
    border-radius: 9px; padding: 6px 10px; selection-background-color: {t.accent}; selection-color: {t.on_accent}; }}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {t.accent}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{ color: {t.faint}; background: {t.sunken}; border-color: {t.border}; }}
QLineEdit[search="true"] {{ background: {t.sunken}; border-color: transparent; border-radius: 10px; padding: 7px 10px; }}
QLineEdit[search="true"]:focus {{ background: {t.surface}; border-color: {t.accent}; }}
QComboBox::drop-down {{ border: none; width: 26px; }}
QComboBox::down-arrow {{ image: url("{down}"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 8px; padding: 4px;
    selection-background-color: {t.accent_soft}; selection-color: {t.text}; }}
QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; width: 22px; border: none; }}
QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; width: 22px; border: none; }}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{up}"); width: 11px; height: 11px; }}
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{down}"); width: 11px; height: 11px; }}

QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border: 1px solid {t.strong}; border-radius: 5px; background: {t.surface}; }}
QCheckBox::indicator:hover {{ border-color: {t.accent}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; image: url("{check}"); }}
QCheckBox::indicator:disabled {{ background: {t.sunken}; border-color: {t.border}; }}

QListView, QListWidget, QTableWidget, QTableView {{ background: transparent; border: none; }}
QListWidget[panel="true"] {{ background: {t.sunken}; border-radius: 10px; padding: 4px; }}
QListWidget::item {{ padding: 6px 8px; border-radius: 7px; }}
QListWidget::item:hover {{ background: {t.sunken}; }}
QListWidget::item:selected {{ background: {t.accent_soft}; color: {t.text}; }}
QTableWidget {{ gridline-color: {t.border}; }}
QTableWidget::item {{ padding: 4px; }}
QHeaderView::section {{ background: {t.surface}; border: none; border-bottom: 1px solid {t.border}; padding: 8px;
    color: {t.muted}; font-weight: 600; }}

QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.strong}; border-radius: 4px; min-height: 36px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.strong}; border-radius: 4px; min-width: 36px; }}
QScrollBar::handle:hover {{ background: {t.faint}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

QMenu {{ background: {t.surface}; border: 1px solid {t.border}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 30px 7px 12px; border-radius: 7px; }}
QMenu::item:selected {{ background: {t.accent_soft}; color: {t.text}; }}
QMenu::item:disabled {{ color: {t.faint}; }}
QMenu::icon {{ padding-left: 10px; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 6px 8px; }}
QMenu::indicator {{ width: 14px; height: 14px; }}

QStatusBar {{ background: {t.surface}; border-top: 1px solid {t.border}; color: {t.muted}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {t.muted}; padding: 0 6px; }}
QProgressBar {{ background: {t.sunken}; border: none; border-radius: 5px; min-height: 10px; max-height: 10px;
    text-align: center; color: transparent; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 5px; }}
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 10px; }}
QDialogButtonBox QPushButton {{ min-width: 88px; }}
QMessageBox {{ background: {t.surface}; }}
QMessageBox QLabel {{ font-size: 10.5pt; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.border}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {t.surface}; border: 1px solid {t.strong}; width: 14px; height: 14px;
    margin: -6px 0; border-radius: 8px; }}
QSlider::handle:horizontal:hover {{ border-color: {t.accent}; }}
'''


def styled(widget, **props):
    """ตั้ง dynamic property ที่ stylesheet ใช้ เช่น styled(btn, primary=True) — คืน widget เดิม"""
    for key, value in props.items():
        widget.setProperty(key, value)
    widget.style().unpolish(widget)      # property เปลี่ยนหลัง Qt จัดสไตล์ไปแล้ว ต้องสั่งจัดใหม่
    widget.style().polish(widget)
    return widget


def size(n: int) -> QSize:
    return QSize(n, n)
