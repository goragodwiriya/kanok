"""ตัววาดแบบพิกเซล (ทดลอง) — วาดไอคอนเป็นช่อง ๆ เหมือนภาพ bitmap แล้วโปรแกรมแปลงเป็นเส้นให้เอง

- เครื่องมือ: ดินสอ ยางลบ เส้นตรง สี่เหลี่ยม วงรี ถังเท · ปุ่มซ้าย = ระบาย ปุ่มขวา = ลบ
- หมุน กลับด้าน เลื่อน (ลูกศร) กลับสี ปรับขนาดตัวรูป/พอดีกรอบ (S) ซูม (Ctrl+ล้อเมาส์) วาดสมมาตรซ้าย-ขวา ย้อนกลับ/ทำซ้ำ
- ตาราง 12–128 ช่องตามความสูงไอคอน (ละเอียดขึ้น = ขอบเรียบใกล้รูปจริงขึ้น แต่ path ใหญ่ขึ้น)
- แปลงเป็นเส้นสองแบบ: ขอบเหลี่ยมตรงตามช่อง หรือขอบเรียบ (ปรับความเรียบได้) — เห็นผลจริงทันทีด้านขวา
- แก้ไอคอนเดิม: แปลงรูปเส้นเป็นช่อง (ช่องที่รูปคลุมเกินครึ่ง) — รายละเอียดเล็กกว่าช่องหายไป
  ตัวแก้แบบเส้น (editor.py) ยังใช้ได้ตามเดิม และเปิดต่อจากที่นี่ได้
"""
from __future__ import annotations

import math
import re

from fontTools.pens.qtPen import QtPen
from fontTools.svgLib.path import parse_path
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QImage, QKeySequence, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSlider, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from . import pixels, theme
from .project import Icon, Project
from .theme import styled
from .widgets import SAMPLE_SIZES, GlyphPreview, render

GRID_SIZES = (12, 14, 16, 20, 24, 32, 48, 64, 96, 128)
MARGIN = 20
MAX_HISTORY = 100
TOOLS = (('pencil', 'ดินสอ', 'pencil', 'B'), ('eraser', 'ยางลบ', 'eraser', 'E'),
         ('line', 'เส้นตรง', 'slash', 'L'), ('rect', 'สี่เหลี่ยม', 'square', 'R'),
         ('ellipse', 'วงรี', 'circle', 'O'), ('fill', 'ถังเท (ระบายพื้นที่ปิด)', 'paint-bucket', 'G'))


def rasterize(paths: list[str], height: float, w: int, h: int, supersample: int = 4) -> pixels.Bitmap:
    """รูปเส้น (พิกัดไอคอน) → ตาราง w×h ช่อง (ช่องละ height/h หน่วย) — ช่องที่รูปคลุมตั้งแต่ครึ่งหนึ่งนับว่าระบาย"""
    from PIL import Image
    ss = supersample
    img = QImage(w * ss, h * ss, QImage.Format.Format_Grayscale8)
    img.fill(0)
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    pen = QtPen(None, path)
    for d in paths:
        parse_path(d, pen)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(h * ss / height, h * ss / height)
    p.fillPath(path, QColor(255, 255, 255))
    p.end()
    big = Image.frombuffer('L', (w * ss, h * ss), bytes(img.constBits()), 'raw', 'L', img.bytesPerLine(), 1)
    small = big.resize((w, h), Image.Resampling.BOX)
    return pixels.Bitmap(w, h, bytes(1 if v >= 128 else 0 for v in small.tobytes()))


def default_grid(project: Project, icon: Icon | None) -> int:
    """ขนาดตาราง: grid ของไอคอนเอง ถ้าไม่มีใช้ grid ที่ไอคอนในชุดใช้มากที่สุด (ช่องจะตรงกับเส้นฐานของฟอนต์)"""
    if icon is not None and icon.grid in GRID_SIZES:
        return icon.grid
    grids = [i.grid for i in project.icons if i.grid in GRID_SIZES]
    return max(set(grids), key=grids.count) if grids else 24


def preview_icon(paths: list[str], width: float, grid: int, height: float) -> Icon:
    raw = {'icon': {'paths': paths, 'width': width, 'grid': grid}, 'properties': {'name': 'pixels', 'code': 0}}
    return Icon(raw, height)


class PixelCanvas(QWidget):
    """ตารางช่องสำหรับวาด — ขนาด widget = ตาราง × ซูม (อยู่ใน QScrollArea)"""
    stroke_started = Signal()       # ก่อนเปลี่ยนภาพ (ให้หน้าต่างเก็บประวัติย้อนกลับ)
    edited = Signal()               # วาดเสร็จหนึ่งครั้ง
    hovered = Signal(int, int)      # ช่องใต้เมาส์ (-1, -1 = นอกตาราง)
    zoom_requested = Signal(int)    # +1 / -1 จาก Ctrl+ล้อเมาส์

    def __init__(self, bitmap: pixels.Bitmap, height: float, parent=None):
        super().__init__(parent)
        self.bitmap = bitmap
        self.height_units = height
        self.zoom = 16
        self.tool = 'pencil'
        self.filled = False
        self.mirror = False
        self.baseline: float | None = None      # พิกัดไอคอน
        self.under: QPainterPath | None = None  # รูปเดิมจาง ๆ ไว้วาดทับ
        self.show_under = True
        self.hover = (-1, -1)
        self._drag = None                       # (ค่า, ช่องเริ่ม, ภาพก่อนลาก)
        self._last = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self._resize()

    def set_bitmap(self, bitmap: pixels.Bitmap):
        self.bitmap = bitmap
        self._resize()
        self.update()

    def set_zoom(self, zoom: int):
        self.zoom = max(2, min(64, zoom))
        self._resize()
        self.update()

    def _resize(self):
        self.setFixedSize(self.bitmap.w * self.zoom + 2 * MARGIN, self.bitmap.h * self.zoom + 2 * MARGIN)

    def cell_at(self, pos: QPointF) -> tuple[int, int]:
        return int((pos.x() - MARGIN) // self.zoom), int((pos.y() - MARGIN) // self.zoom)

    # ------------------------------------------------------------ วาดบนตาราง

    def _apply(self, fn, x0: int, y0: int, x1: int, y1: int):
        fn(x0, y0, x1, y1)
        if self.mirror:
            m = self.bitmap.w - 1
            fn(m - x0, y0, m - x1, y1)

    def _draw(self, value: int, start, end):
        b = self.bitmap
        if self.tool in ('pencil', 'eraser', 'line'):
            self._apply(lambda a, c, d, e: b.line(a, c, d, e, value), *start, *end)
        elif self.tool == 'rect':
            self._apply(lambda a, c, d, e: b.rect(a, c, d, e, value, self.filled), *start, *end)
        elif self.tool == 'ellipse':
            self._apply(lambda a, c, d, e: b.ellipse(a, c, d, e, value, self.filled), *start, *end)
        elif self.tool == 'fill':
            self._apply(lambda a, c, _d, _e: b.fill(a, c, value), *start, *end)

    def mousePressEvent(self, event):
        if event.button() not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton) or self._drag:
            return
        cell = self.cell_at(event.position())
        value = 0 if self.tool == 'eraser' else 1
        if event.button() == Qt.MouseButton.RightButton:
            value = 1 - value
        self.stroke_started.emit()
        self._drag = (value, cell, self.bitmap.copy())
        self._last = cell
        self._draw(value, cell, cell)
        self.update()
        if self.tool == 'fill':
            self._finish()

    def mouseMoveEvent(self, event):
        cell = self.cell_at(event.position())
        if cell != self.hover:
            self.hover = cell
            self.hovered.emit(*(cell if self.bitmap.inside(*cell) else (-1, -1)))
            self.update()
        if not self._drag or cell == self._last:
            return
        value, start, before = self._drag
        if self.tool in ('pencil', 'eraser'):
            self._draw(value, self._last, cell)
        else:                                   # เส้นตรง/สี่เหลี่ยม/วงรี: วาดใหม่จากภาพก่อนลากทุกครั้ง
            self.bitmap.data = bytearray(before.data)
            self._draw(value, start, cell)
        self._last = cell
        self.update()

    def mouseReleaseEvent(self, event):
        if self._drag:
            self._finish()

    def _finish(self):
        self._drag = self._last = None
        self.edited.emit()

    def leaveEvent(self, event):
        self.hover = (-1, -1)
        self.hovered.emit(-1, -1)
        self.update()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom_requested.emit(1 if event.angleDelta().y() > 0 else -1)
            event.accept()
        else:
            event.ignore()                      # เลื่อนหน้าด้วย QScrollArea

    def paintEvent(self, event):
        t = theme.tokens()
        b, z = self.bitmap, self.zoom
        p = QPainter(self)
        board = QRectF(MARGIN, MARGIN, b.w * z, b.h * z)
        p.fillRect(board, QColor(t.canvas))
        if self.under is not None and self.show_under:
            p.save()
            p.translate(MARGIN, MARGIN)
            s = b.h * z / self.height_units
            p.scale(s, s)
            under = QColor(t.accent)
            under.setAlpha(55)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.fillPath(self.under, under)
            p.restore()
        data = bytes(b.data)                     # ภาพ 1 พิกเซลต่อช่อง ขยายแบบไม่เกลี่ย — เร็วพอสำหรับตาราง 128
        cells = QImage(data, b.w, b.h, b.w, QImage.Format.Format_Indexed8)
        cells.setColorTable([0, QColor(t.text).rgba()])
        p.drawImage(board, cells)
        step = 1 if z >= 6 else 8               # ช่องเล็กเกินไป: ตีเส้นทุก 8 ช่องแทน
        p.setPen(QPen(QColor(t.grid if t.name == 'dark' else t.border), 1))
        for x in range(step, b.w, step):
            p.drawLine(QPointF(MARGIN + x * z, MARGIN), QPointF(MARGIN + x * z, MARGIN + b.h * z))
        for y in range(step, b.h, step):
            p.drawLine(QPointF(MARGIN, MARGIN + y * z), QPointF(MARGIN + b.w * z, MARGIN + y * z))
        mid = QPen(QColor(t.accent), 1, Qt.PenStyle.DotLine)
        p.setPen(mid)
        p.drawLine(QPointF(MARGIN + b.w * z / 2, MARGIN), QPointF(MARGIN + b.w * z / 2, MARGIN + b.h * z))
        p.drawLine(QPointF(MARGIN, MARGIN + b.h * z / 2), QPointF(MARGIN + b.w * z, MARGIN + b.h * z / 2))
        if self.baseline is not None:
            y = MARGIN + self.baseline / self.height_units * b.h * z
            p.setPen(QPen(QColor(t.warning), 1.5, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(MARGIN - 8, y), QPointF(MARGIN + b.w * z + 8, y))
        p.setPen(QPen(QColor(t.strong), 1))
        p.drawRect(board)
        hx, hy = self.hover
        if b.inside(hx, hy) and not self._drag:
            p.setPen(QPen(QColor(t.accent), 2))
            p.drawRect(QRectF(MARGIN + hx * z, MARGIN + hy * z, z, z))
            if self.mirror:
                p.drawRect(QRectF(MARGIN + (b.w - 1 - hx) * z, MARGIN + hy * z, z, z))


class PixelEditor(QDialog):
    """ผล: result_paths, result_width, result_grid และ edit_after (เปิดตัวแก้แบบเส้นต่อ)"""

    def __init__(self, parent, project: Project, icon: Icon | None, title: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(1180, 780)
        self.project, self.icon = project, icon
        self.height_units = project.height
        self.result_paths: list[str] = []
        self.result_width = float(project.height)
        self.result_grid = 0
        self.edit_after = False
        self.history: list[pixels.Bitmap] = []
        self.future: list[pixels.Bitmap] = []
        self.pristine = icon is not None        # ยังไม่ได้แก้ — เปลี่ยนขนาดตารางแล้วแปลงจากรูปเส้นใหม่ได้ (คมกว่าย่อภาพ)
        self.timer = QTimer(self, singleShot=True, interval=120)
        self.timer.timeout.connect(self.convert)

        grid = default_grid(project, icon)
        self.canvas = PixelCanvas(self._initial(grid), self.height_units)
        if icon is not None:
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.WindingFill)
            pen = QtPen(None, path)
            for d in icon.paths:
                parse_path(d, pen)
            self.canvas.under = path
        self.canvas.stroke_started.connect(self._remember)
        self.canvas.edited.connect(self._edited)
        self.canvas.hovered.connect(self._hover)
        self.canvas.zoom_requested.connect(lambda step: self.zoom_by(step))

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)
        head = QHBoxLayout()
        head.addWidget(styled(QLabel(title), role='h2'))
        head.addWidget(styled(QLabel('ทดลอง'), role='pill'))
        head.addStretch()
        root.addLayout(head)
        hint = styled(QLabel('ปุ่มซ้าย = ระบาย · ปุ่มขวา = ลบ · ลูกศร = เลื่อนทั้งภาพ · Ctrl+ล้อเมาส์ = ซูม'
                             + (' · แปลงรูปเดิมเป็นช่องแล้ว รายละเอียดที่เล็กกว่าช่องจะหาย (กดยกเลิกถ้าไม่ต้องการเปลี่ยน)'
                                if icon is not None else '')), role='muted')
        hint.setWordWrap(True)
        root.addWidget(hint)

        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._tool_rail())
        middle = styled(QFrame(), card=True)
        mid = QVBoxLayout(middle)
        mid.setContentsMargins(10, 10, 10, 10)
        mid.addLayout(self._command_bar())
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.canvas)
        self.scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.scroll.setWidgetResizable(False)
        mid.addWidget(self.scroll, 1)
        self.cell_info = styled(QLabel(), role='caption')
        mid.addWidget(self.cell_info)
        body.addWidget(middle, 1)
        body.addWidget(self._result_panel())
        root.addLayout(body, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = styled(QPushButton('ยกเลิก'), quiet=True)
        cancel.clicked.connect(self.reject)
        self.vector_btn = QPushButton('แก้ต่อแบบเส้น')
        theme.bind(self.vector_btn, 'pen-tool')
        self.vector_btn.setToolTip('ใช้รูปนี้ แล้วเปิดตัวแก้แบบเส้น (จุด เส้นโค้ง) ต่อ')
        self.vector_btn.clicked.connect(lambda: self.finish(True))
        self.ok_btn = styled(QPushButton('ใช้รูปนี้'), primary=True)
        theme.bind(self.ok_btn, 'check', 'on_accent')
        self.ok_btn.clicked.connect(lambda: self.finish(False))
        for b in (cancel, self.vector_btn, self.ok_btn):
            buttons.addWidget(b)
        root.addLayout(buttons)

        self._shortcuts()
        self._set_grid_combo(self.canvas.bitmap.h)
        self._sync()
        QTimer.singleShot(0, self.zoom_fit)
        self.canvas.setFocus()

    # ------------------------------------------------------------ สร้างหน้าจอ

    def _initial(self, grid: int) -> pixels.Bitmap:
        if self.icon is None:
            return pixels.Bitmap(grid, grid)
        w = max(1, round(self.icon.width / self.height_units * grid))
        return rasterize(self.icon.paths, self.height_units, w, grid)

    def _tool_rail(self) -> QFrame:
        rail = styled(QFrame(), card=True)
        col = QVBoxLayout(rail)
        col.setContentsMargins(6, 8, 6, 8)
        col.setSpacing(2)
        self.tool_group = QButtonGroup(self)
        self.tool_buttons = {}
        for key, text, icon_name, key_seq in TOOLS:
            btn = QToolButton()
            theme.bind(btn, icon_name)
            btn.setIconSize(QSize(20, 20))
            btn.setCheckable(True)
            btn.setToolTip(f'{text}  ({key_seq})')
            btn.clicked.connect(lambda _=False, k=key: self.set_tool(k))
            self.tool_group.addButton(btn)
            self.tool_buttons[key] = btn
            col.addWidget(btn)
        col.addSpacing(8)
        self.filled_btn = QToolButton()
        theme.bind(self.filled_btn, 'squares-unite')
        self.filled_btn.setIconSize(QSize(20, 20))
        self.filled_btn.setCheckable(True)
        self.filled_btn.setToolTip('สี่เหลี่ยม/วงรีแบบทึบ  (F)')
        self.filled_btn.toggled.connect(lambda on: setattr(self.canvas, 'filled', on))
        col.addWidget(self.filled_btn)
        self.mirror_btn = QToolButton()
        theme.bind(self.mirror_btn, 'square-split-horizontal')
        self.mirror_btn.setIconSize(QSize(20, 20))
        self.mirror_btn.setCheckable(True)
        self.mirror_btn.setToolTip('วาดสมมาตรซ้าย-ขวา  (M)')
        self.mirror_btn.toggled.connect(lambda on: (setattr(self.canvas, 'mirror', on), self.canvas.update()))
        col.addWidget(self.mirror_btn)
        col.addStretch()
        self.tool_buttons['pencil'].setChecked(True)
        return rail

    def _cmd(self, row: QHBoxLayout, icon_name: str, tip: str, slot, keys: str = '') -> QToolButton:
        btn = QToolButton()
        theme.bind(btn, icon_name)
        btn.setIconSize(QSize(20, 20))
        btn.setToolTip(tip + (f'  ({keys})' if keys else ''))
        btn.clicked.connect(slot)
        row.addWidget(btn)
        return btn

    @staticmethod
    def _divider() -> QFrame:
        return styled(QFrame(), divider=True)

    def _command_bar(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(2)
        self.undo_btn = self._cmd(row, 'undo-2', 'ย้อนกลับ', self.undo, 'Ctrl+Z')
        self.redo_btn = self._cmd(row, 'redo-2', 'ทำซ้ำ', self.redo, 'Ctrl+Shift+Z')
        row.addWidget(self._divider())
        self._cmd(row, 'rotate-ccw', 'หมุนทวนเข็ม 90°', lambda: self.command('rotate_ccw'), '[')
        self._cmd(row, 'rotate-cw', 'หมุนตามเข็ม 90°', lambda: self.command('rotate_cw'), ']')
        self._cmd(row, 'flip-horizontal-2', 'กลับซ้าย-ขวา', lambda: self.command('flip_h'), 'H')
        self._cmd(row, 'flip-vertical-2', 'กลับบน-ล่าง', lambda: self.command('flip_v'), 'V')
        self._cmd(row, 'contrast', 'กลับสี (ช่องว่าง ↔ ช่องระบาย)', lambda: self.command('invert'), 'I')
        self._cmd(row, 'trash-2', 'ล้างทั้งหมด', lambda: self.command('clear'))
        self._cmd(row, 'scaling', 'ปรับขนาดรูป — ย่อ/ขยายตัวรูปจริง ไม่ใช่ซูม (พอดีกรอบก็ได้)', self.scale_dialog, 'S')
        row.addWidget(self._divider())
        self._cmd(row, 'zoom-out', 'ซูมออก', lambda: self.zoom_by(-1), 'Ctrl+-')
        self._cmd(row, 'zoom-in', 'ซูมเข้า', lambda: self.zoom_by(1), 'Ctrl+=')
        self._cmd(row, 'maximize', 'พอดีหน้าต่าง', self.zoom_fit, 'Ctrl+0')
        row.addWidget(self._divider())
        self.under_btn = QToolButton()
        theme.bind(self.under_btn, 'layers')
        self.under_btn.setIconSize(QSize(20, 20))
        self.under_btn.setCheckable(True)
        self.under_btn.setChecked(self.icon is not None)
        self.under_btn.setEnabled(self.icon is not None)
        self.under_btn.setToolTip('แสดงรูปเส้นเดิมจาง ๆ ใต้ตาราง ไว้วาดทับ')
        self.under_btn.toggled.connect(lambda on: (setattr(self.canvas, 'show_under', on), self.canvas.update()))
        row.addWidget(self.under_btn)
        row.addStretch()
        row.addWidget(styled(QLabel('ตาราง'), role='muted'))
        self.grid_combo = QComboBox()
        self.grid_combo.setToolTip('จำนวนช่องตามความสูงไอคอน — ช่องยิ่งมาก รายละเอียดยิ่งละเอียด')
        self.grid_combo.activated.connect(lambda _i: self.change_grid(self.grid_combo.currentData()))
        row.addWidget(self.grid_combo)
        return row

    def _result_panel(self) -> QFrame:
        panel = styled(QFrame(), card=True)
        panel.setFixedWidth(300)
        col = QVBoxLayout(panel)
        col.setContentsMargins(14, 14, 14, 14)
        col.setSpacing(8)
        col.addWidget(styled(QLabel('แปลงเป็นเส้น'), role='h3'))
        modes = QHBoxLayout()
        self.mode_pixel = self._chip('ขอบเหลี่ยม', 'Bitmap → ขอบตรงตามช่องทุกจุด (ภาพแบบ pixel art)')
        self.mode_smooth = self._chip('ขอบเรียบ', 'เส้นทแยงตรง มุมมน วงกลมเนียน — มุมของรูปเหลี่ยม (ขอบยาวตั้งแต่ 2 ช่อง) ยังคม')
        self.mode_pixel.setChecked(True)
        for chip in (self.mode_pixel, self.mode_smooth):
            chip.toggled.connect(lambda on: on and self._mode_changed())
            modes.addWidget(chip)
        modes.addStretch()
        col.addLayout(modes)
        self.smooth_row = QWidget()
        smooth_layout = QHBoxLayout(self.smooth_row)
        smooth_layout.setContentsMargins(0, 0, 0, 0)
        smooth_layout.addWidget(styled(QLabel('ความเรียบ'), role='muted'))
        self.smoothness = QSlider(Qt.Orientation.Horizontal)
        self.smoothness.setRange(1, 6)
        self.smoothness.setValue(3)
        self.smoothness.setToolTip('มาก = โค้งเนียนขึ้น แต่รายละเอียดเล็ก ๆ และปลายเส้นบางลง')
        self.smoothness.valueChanged.connect(lambda _v: self.timer.start())
        smooth_layout.addWidget(self.smoothness, 1)
        self.smooth_row.hide()
        col.addWidget(self.smooth_row)
        self.preview = GlyphPreview()
        col.addWidget(self.preview, 1)
        samples = QHBoxLayout()
        self.samples = []
        for size in SAMPLE_SIZES:
            label = QLabel()
            label.setFixedSize(size + 10, 54)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            label.setToolTip(f'{size}px')
            samples.addWidget(label)
            self.samples.append(label)
        samples.addStretch()
        col.addLayout(samples)
        self.status = styled(QLabel(), role='caption')
        self.status.setWordWrap(True)
        col.addWidget(self.status)
        return panel

    @staticmethod
    def _chip(text: str, tip: str) -> QToolButton:
        chip = styled(QToolButton(), chip=True)
        chip.setText(text)
        chip.setToolTip(tip)
        chip.setCheckable(True)
        chip.setAutoExclusive(True)
        return chip

    def _shortcuts(self):
        def add(keys, slot):
            act = QAction(self)
            act.setShortcuts([QKeySequence(k) for k in keys])
            act.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            act.triggered.connect(slot)
            self.addAction(act)
        add(['Ctrl+Z'], self.undo)
        add(['Ctrl+Shift+Z', 'Ctrl+Y'], self.redo)
        for key, _t, _i, keys in TOOLS:
            add([keys], lambda k=key: self.set_tool(k))
        add(['F'], self.filled_btn.toggle)
        add(['M'], self.mirror_btn.toggle)
        add(['['], lambda: self.command('rotate_ccw'))
        add([']'], lambda: self.command('rotate_cw'))
        add(['H'], lambda: self.command('flip_h'))
        add(['V'], lambda: self.command('flip_v'))
        add(['I'], lambda: self.command('invert'))
        add(['S'], self.scale_dialog)
        add(['Left'], lambda: self.command('shift', -1, 0))
        add(['Right'], lambda: self.command('shift', 1, 0))
        add(['Up'], lambda: self.command('shift', 0, -1))
        add(['Down'], lambda: self.command('shift', 0, 1))
        add(['Ctrl+=', 'Ctrl++'], lambda: self.zoom_by(1))
        add(['Ctrl+-'], lambda: self.zoom_by(-1))
        add(['Ctrl+0'], self.zoom_fit)

    # ------------------------------------------------------------ คำสั่ง

    def set_tool(self, key: str):
        self.canvas.tool = key
        self.tool_buttons[key].setChecked(True)

    def _remember(self):
        self.history.append(self.canvas.bitmap.copy())
        del self.history[:-MAX_HISTORY]
        self.future.clear()

    def _edited(self):
        if self.history and self.history[-1] == self.canvas.bitmap:
            self.history.pop()                  # คลิกแล้วไม่มีอะไรเปลี่ยน ไม่ต้องเก็บไว้ย้อน
            return
        self.pristine = False
        self._sync()

    def command(self, name: str, *args):
        self._remember()
        getattr(self.canvas.bitmap, name)(*args)
        self.canvas.update()
        self._edited()

    def undo(self):
        if self.history:
            self.future.append(self.canvas.bitmap)
            self._restore(self.history.pop())

    def redo(self):
        if self.future:
            self.history.append(self.canvas.bitmap)
            self._restore(self.future.pop())

    def _restore(self, bitmap: pixels.Bitmap):
        size_changed = bitmap.h != self.canvas.bitmap.h or bitmap.w != self.canvas.bitmap.w
        self.canvas.set_bitmap(bitmap)
        if size_changed:
            self._set_grid_combo(bitmap.h)
            self.zoom_fit()
        self._sync()

    def _set_grid_combo(self, h: int):
        """รายการขนาดตาม "จำนวนช่องตามความสูง" — ไอคอนกว้างไม่เท่าสูง ความกว้างปรับตามสัดส่วนเดิม"""
        self.grid_combo.blockSignals(True)
        self.grid_combo.clear()
        b = self.canvas.bitmap
        for n in sorted({*GRID_SIZES, h}):
            self.grid_combo.addItem(f'{round(b.w * n / b.h)} × {n}', n)
        self.grid_combo.setCurrentIndex(self.grid_combo.findData(h))
        self.grid_combo.blockSignals(False)

    def change_grid(self, h: int):
        b = self.canvas.bitmap
        if h == b.h:
            return
        w = max(1, round(b.w * h / b.h))
        self.history.append(b.copy())
        self.future.clear()
        if self.pristine and self.icon is not None:   # ยังไม่ได้แก้: แปลงจากรูปเส้นใหม่ คมกว่าย่อ/ขยายช่อง
            new = rasterize(self.icon.paths, self.height_units, w, h)
        else:
            new = b.resized(w, h)
        self.canvas.set_bitmap(new)
        self._set_grid_combo(h)
        self.zoom_fit()
        self._sync()

    def scale_dialog(self):
        if self.canvas.bitmap.bounds() is None:
            self.cell_info.setText('ยังไม่มีรูปให้ปรับขนาด')
            return
        ScaleDialog(self).exec()

    def zoom_by(self, step: int):
        z = self.canvas.zoom
        self.canvas.set_zoom(z + step * max(1, z // 4))

    def zoom_fit(self):
        b = self.canvas.bitmap
        view = self.scroll.viewport().size()
        z = min((view.width() - 2 * MARGIN - 4) // b.w, (view.height() - 2 * MARGIN - 4) // b.h)
        self.canvas.set_zoom(max(2, z))

    def _hover(self, x: int, y: int):
        b = self.canvas.bitmap
        unit = self.height_units / b.h
        base = f'ตาราง {b.w} × {b.h} ช่อง · ช่องละ {unit:.4g} หน่วย · ระบาย {b.count()} ช่อง'
        self.cell_info.setText(base + (f' · ช่อง ({x}, {y})' if x >= 0 else ''))

    # ------------------------------------------------------------ แปลงเป็นเส้น

    def _grid_for_result(self) -> int:
        """grid ที่บันทึก: ไอคอนเดิมใช้ grid เดิม (เปลี่ยนแล้วฟอนต์เลื่อนรูปขึ้นลง) ไอคอนใหม่ใช้จำนวนแถวของตาราง"""
        return self.icon.grid if self.icon is not None else self.canvas.bitmap.h

    def _sync(self):
        m = self.project.metrics
        self.canvas.baseline = m.ascent / m.scale - self.project.baseline_shift(self._grid_for_result()) / m.scale
        self.canvas.update()
        self.undo_btn.setEnabled(bool(self.history))
        self.redo_btn.setEnabled(bool(self.future))
        self._hover(-1, -1)
        self.timer.start()

    def convert(self):
        b = self.canvas.bitmap
        smooth = self.mode_smooth.isChecked()
        try:
            if smooth:
                paths, width = pixels.smooth_paths(b, self.height_units, self.smoothness.value())
            else:
                paths, width = b.to_paths(self.height_units)
        except Exception as e:          # ไม่ควรเกิด — แจ้งในหน้าต่าง ไม่ปิดโปรแกรม
            self.result_paths = []
            self.status.setText(f'แปลงไม่ได้: {type(e).__name__}: {e}')
            self.preview.show_icon(None, None, 'แปลงไม่ได้')
            self._sync_buttons()
            return
        if self.icon is not None and b.w == max(1, round(self.icon.width / self.height_units * b.h)):
            width = self.icon.width             # ตารางกว้างเท่าเดิม: คงความกว้างตัวอักษรเดิม
        self.result_paths, self.result_width, self.result_grid = paths, width, self._grid_for_result()
        if not paths:
            self.preview.show_icon(None, None, 'ยังไม่ได้วาด')
            for label in self.samples:
                label.clear()
            self.status.setText('วาดบนตารางด้านซ้าย แล้วดูผลที่นี่')
            self._sync_buttons()
            return
        shown = preview_icon(paths, width, self.result_grid, self.height_units)
        self.preview.show_icon(self.project, shown)
        dpr = self.devicePixelRatioF()
        for size, label in zip(SAMPLE_SIZES, self.samples):
            label.setPixmap(render(self.project, shown, size, dpr=dpr))
        nodes = sum(len(re.findall(r'-?\d*\.?\d+', d)) for d in paths) // 2     # จำนวนจุดโดยประมาณ (คู่พิกัด)
        self.status.setText(f'{"ขอบเรียบ" if smooth else "ขอบเหลี่ยม"} · {nodes} จุด · กว้าง {width:g} หน่วย'
                            + (' · เส้นเยอะ ลองตารางเล็กลงหรือขอบเรียบ' if nodes > 600 else ''))
        self._sync_buttons()

    def _mode_changed(self):
        self.smooth_row.setVisible(self.mode_smooth.isChecked())
        self.timer.start()

    def _sync_buttons(self):
        for b in (self.ok_btn, self.vector_btn):
            b.setEnabled(bool(self.result_paths))

    def finish(self, edit_after: bool):
        if self.timer.isActive():
            self.timer.stop()
        self.convert()
        if not self.result_paths:
            return
        self.edit_after = edit_after
        self.accept()


class ScaleDialog(QDialog):
    """ปรับขนาดตัวรูป (ไม่ใช่ซูม) — เห็นผลบนตารางทันที · ตกลง = เก็บ (ย้อนกลับได้) · ยกเลิก = คืนรูปเดิม
    คิดจากรูปตอนเปิดหน้าต่างเสมอ ไม่ย่อขยายซ้อนกันจนรูปเพี้ยน"""

    def __init__(self, editor: PixelEditor):
        super().__init__(editor)
        self.setWindowTitle('ปรับขนาดรูป')
        self.editor = editor
        self.base = editor.canvas.bitmap.copy()
        self.box = self.base.bounds()
        self.from_vector = editor.pristine and editor.icon is not None
        x0, y0, x1, y1 = self.box
        b = self.base

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        layout.addWidget(styled(QLabel('ปรับขนาดรูป'), role='h2'))
        layout.addWidget(styled(QLabel(f'รูปตอนนี้ {x1 - x0} × {y1 - y0} ช่อง ในตาราง {b.w} × {b.h}'), role='muted'))
        row = QHBoxLayout()
        self.percent = QSpinBox()
        self.percent.setRange(10, 800)
        self.percent.setSingleStep(5)
        self.percent.setSuffix(' %')
        self.percent.setValue(100)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(10, 400)
        self.slider.setValue(100)
        self.slider.valueChanged.connect(self.percent.setValue)
        self.percent.valueChanged.connect(self._percent_changed)
        row.addWidget(self.slider, 1)
        row.addWidget(self.percent)
        layout.addLayout(row)
        quick = QHBoxLayout()
        for value in (50, 75, 125, 150, 200):
            btn = styled(QToolButton(), chip=True)
            btn.setText(f'{value}%')
            btn.clicked.connect(lambda _=False, v=value: self.percent.setValue(v))
            quick.addWidget(btn)
        quick.addStretch()
        layout.addLayout(quick)
        fit_row = QHBoxLayout()
        fit = QPushButton('พอดีกรอบ')
        theme.bind(fit, 'maximize')
        fit.setToolTip('ขยาย/ย่อให้รูปเต็มตารางโดยไม่บิดสัดส่วน แล้ววางกลางตาราง')
        fit.clicked.connect(self.fit)
        fit_row.addWidget(fit)
        fit_row.addWidget(styled(QLabel('เว้นขอบ'), role='muted'))
        self.margin = QSpinBox()
        self.margin.setRange(0, max(0, min(b.w, b.h) // 4))
        self.margin.setValue(max(0, round(b.h / 16)))
        self.margin.setSuffix(' ช่อง')
        fit_row.addWidget(self.margin)
        fit_row.addStretch()
        layout.addLayout(fit_row)
        self.center = QCheckBox('วางกลางตาราง')
        self.center.setToolTip('ไม่เลือก = ย่อขยายรอบกึ่งกลางของรูปเอง (รูปอยู่ที่เดิม)')
        self.center.toggled.connect(lambda _on: self.preview())
        layout.addWidget(self.center)
        self.result_label = styled(QLabel(), role='caption')
        self.result_label.setWordWrap(True)
        layout.addWidget(self.result_label)
        if self.from_vector:
            layout.addWidget(styled(QLabel('ยังไม่ได้แก้รูป: ย่อขยายจากรูปเส้นเดิมแล้วแปลงเป็นช่องใหม่ (คมกว่า)'),
                                    role='caption'))
        from .dialogs import action_buttons
        layout.addWidget(action_buttons(self, 'ใช้ขนาดนี้'))
        self.preview()

    def _percent_changed(self, value: int):
        self.slider.blockSignals(True)
        self.slider.setValue(min(400, value))
        self.slider.blockSignals(False)
        self.preview()

    def fit(self):
        factor = self.base.fit_scale(self.margin.value())
        self.center.blockSignals(True)
        self.center.setChecked(True)
        self.center.blockSignals(False)
        self.percent.setValue(max(10, min(800, math.floor(factor * 100))))
        self.preview()

    def _placement(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """(กึ่งกลางรูปเดิม, ตำแหน่งที่กึ่งกลางรูปไปอยู่)"""
        x0, y0, x1, y1 = self.box
        origin = ((x0 + x1) / 2, (y0 + y1) / 2)
        return origin, ((self.base.w / 2, self.base.h / 2) if self.center.isChecked() else origin)

    def scaled(self) -> pixels.Bitmap:
        b, f = self.base, self.percent.value() / 100
        origin, target = self._placement()
        if self.from_vector:
            from .compare import transformed
            unit = self.editor.height_units / b.h
            m = (f, 0, 0, f, (target[0] - origin[0] * f) * unit, (target[1] - origin[1] * f) * unit)
            return rasterize(transformed(self.editor.icon.paths, m), self.editor.height_units, b.w, b.h)
        return b.scaled(f, f, origin, target)

    def preview(self):
        result = self.scaled()
        self.editor.canvas.set_bitmap(result)
        box = result.bounds()
        if box is None:
            self.result_label.setText('เล็กจนรูปหายหมด')
            return
        x0, y0, x1, y1 = box
        ox0, oy0, ox1, oy1 = self.box
        f = self.percent.value() / 100
        half_w, half_h = (ox1 - ox0) * f / 2, (oy1 - oy0) * f / 2
        (cx, cy) = self._placement()[1]
        over = cx - half_w < -0.01 or cy - half_h < -0.01 or cx + half_w > result.w + 0.01 or cy + half_h > result.h + 0.01
        self.result_label.setText(f'ได้ {x1 - x0} × {y1 - y0} ช่อง' + (' · บางส่วนล้นตารางและจะหายไป' if over else ''))

    def accept(self):
        result = self.editor.canvas.bitmap
        self.editor.canvas.set_bitmap(self.base)
        if result != self.base:
            self.editor._remember()
            self.editor.canvas.set_bitmap(result)
            self.editor.pristine = False
            self.editor._sync()
        super().accept()

    def reject(self):
        self.editor.canvas.set_bitmap(self.base)
        super().reject()
