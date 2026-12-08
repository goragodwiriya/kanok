"""หน้าต่าง "เปรียบเทียบรูป" — ขนาดเท่ากันไหม ตำแหน่งตรงกันไหม ซ้อนทับกันพอดีไหม

- ทีละคู่: เลือก A และ B จากชุดนี้หรือจากไฟล์ (ฟอนต์ selection.json SVG zip) ดูแบบซ้อนกัน แบบส่วนต่าง หรือวางข้างกัน
  ปรับ A (ไอคอนในชุดนี้) ให้ขนาด/ตำแหน่งตรงกับ B ได้ ย้อนกลับได้
- ทั้งชุด: เทียบทุกไอคอนในชุดกับฟอนต์/ชุดอื่น จับคู่ด้วย codepoint หรือชื่อ เรียงตัวที่ต่างมากสุดขึ้นก่อน
ตัวเลขทั้งหมดมาจาก compare.py (พิกัดในฟอนต์ สูง = ความสูงของชุด)
"""
from __future__ import annotations

from pathlib import Path

from fontTools.pens.qtPen import QtPen
from fontTools.svgLib.path import parse_path
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout,
                               QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem, QProgressBar, QPushButton,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from . import compare, theme
from .project import Project
from .theme import styled

FILE_FILTER = ('ฟอนต์และชุดไอคอน (*.ttf *.otf *.woff *.woff2 *.json *.zip *.svg);;'
               'ภาพ (*.png *.jpg *.jpeg *.webp);;ทุกไฟล์ (*)')
SOURCE_ROLE = Qt.ItemDataRole.UserRole + 10


def colors() -> tuple[QColor, QColor]:
    """สีของ A (ฟ้า = สีหลักของธีม) และ B (ส้ม) — ต่างกันชัดทั้งธีมสว่างและมืด ไม่ใช้แดง/เขียวคู่กัน"""
    t = theme.tokens()
    return QColor(t.accent), QColor('#ea580c' if t.name == 'light' else '#fb923c')


def shape_path(shape: compare.Shape) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    pen = QtPen(None, path)
    for d in shape.paths:
        parse_path(d, pen)
    return path


def shape_pixmap(shape: compare.Shape, size: int, height: float, color: QColor, dpr: float = 1.0) -> QPixmap:
    """รูปในกรอบ em (กว้าง = ความกว้างตัวอักษร สูง = ความสูงของชุด) แบบเดียวกับที่ฟอนต์แสดง"""
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    w = max(shape.width, 1.0)
    s = size / max(w, height)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate((size - w * s) / 2, (size - height * s) / 2)
    p.scale(s, s)
    p.fillPath(shape_path(shape), color)
    p.end()
    return pm


class OverlayView(QWidget):
    """ภาพเทียบ: overlay = ซ้อนโปร่ง · diff = เฉพาะ A / เฉพาะ B / ทับกัน · side = วางข้างกัน"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(360, 360)
        self.a: compare.Shape | None = None
        self.b: compare.Shape | None = None
        self.height_units = 1024.0
        self.baseline: float | None = None
        self.mode = 'overlay'
        self.boxes = True

    def set_shapes(self, a, b, height: float, baseline: float | None):
        self.a, self.b, self.height_units, self.baseline = a, b, height, baseline
        self.update()

    def set_mode(self, mode: str):
        self.mode = mode
        self.update()

    def set_boxes(self, on: bool):
        self.boxes = on
        self.update()

    # ------------------------------------------------------------ วาด

    def _frame(self, shapes) -> QRectF:
        """กรอบที่ต้องแสดง: กรอบ em รวมส่วนที่ล้นออกนอกกรอบ"""
        frame = QRectF(0, 0, max(s.width for s in shapes), self.height_units)
        for s in shapes:
            frame = frame.united(shape_path(s).boundingRect())
        return frame

    def _guides(self, p: QPainter, frame: QRectF, width: float, s: float):
        t = theme.tokens()
        p.setPen(QPen(QColor(t.strong), 1 / s))
        p.drawRect(QRectF(0, 0, width, self.height_units))
        if self.baseline is not None:
            p.setPen(QPen(QColor(t.warning), 1 / s, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(frame.left(), self.baseline), QPointF(frame.right(), self.baseline))

    def _box(self, p: QPainter, shape, color: QColor, s: float):
        box = shape_path(shape).boundingRect()
        if box.isEmpty():
            return
        p.setPen(QPen(color, 1.5 / s, Qt.PenStyle.DashLine))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(box)
        c, r = box.center(), 10 / s
        p.setPen(QPen(color, 1.5 / s))
        p.drawLine(QPointF(c.x() - r, c.y()), QPointF(c.x() + r, c.y()))
        p.drawLine(QPointF(c.x(), c.y() - r), QPointF(c.x(), c.y() + r))

    def paintEvent(self, event):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        back = QPainterPath()
        back.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.fillPath(back, QColor(t.sunken))
        shapes = [s for s in (self.a, self.b) if s is not None]
        if not shapes:
            p.setPen(QColor(t.faint))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, 'เลือกรูป A และ B')
            return
        if self.mode == 'side' and len(shapes) == 2:
            half = QRectF(self.rect()).adjusted(24, 24, -24, -24)
            w = (half.width() - 24) / 2
            for i, (shape, color) in enumerate(zip(shapes, colors())):
                area = QRectF(half.left() + i * (w + 24), half.top(), w, half.height())
                self._draw_single(p, shape, color, area, self._frame(shapes))
            return
        area = QRectF(self.rect()).adjusted(24, 24, -24, -24)
        frame = self._frame(shapes)
        s = min(area.width() / frame.width(), area.height() / frame.height())
        p.save()
        p.translate(area.center().x() - frame.center().x() * s, area.center().y() - frame.center().y() * s)
        p.scale(s, s)
        self._guides(p, frame, max(sh.width for sh in shapes), s)
        p.restore()
        if self.mode == 'diff' and len(shapes) == 2:
            self._draw_diff(p, area, frame, s)
        else:
            p.save()
            p.translate(area.center().x() - frame.center().x() * s, area.center().y() - frame.center().y() * s)
            p.scale(s, s)
            for shape, color in zip((self.a, self.b), colors()):
                if shape is not None:
                    c = QColor(color)
                    c.setAlpha(150 if len(shapes) == 2 else 255)
                    p.fillPath(shape_path(shape), c)
            p.restore()
        if self.boxes:
            p.save()
            p.translate(area.center().x() - frame.center().x() * s, area.center().y() - frame.center().y() * s)
            p.scale(s, s)
            for shape, color in zip((self.a, self.b), colors()):
                if shape is not None:
                    self._box(p, shape, color, s)
            p.restore()

    def _draw_single(self, p: QPainter, shape, color: QColor, area: QRectF, frame: QRectF):
        s = min(area.width() / frame.width(), area.height() / frame.height())
        p.save()
        p.translate(area.center().x() - frame.center().x() * s, area.center().y() - frame.center().y() * s)
        p.scale(s, s)
        self._guides(p, frame, shape.width, s)
        p.fillPath(shape_path(shape), color)
        if self.boxes:
            self._box(p, shape, color, s)
        p.restore()

    def _draw_diff(self, p: QPainter, area: QRectF, frame: QRectF, s: float):
        """ส่วนต่างด้วยการผสมภาพ (ขอบลบรอยหยักถูกต้อง ไม่ต้องคำนวณ boolean ของเส้น)"""
        dpr = self.devicePixelRatioF()
        size = QSize(round(self.width() * dpr), round(self.height() * dpr))

        def layer(shape, color) -> QImage:
            img = QImage(size, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(Qt.GlobalColor.transparent)
            q = QPainter(img)
            q.setRenderHint(QPainter.RenderHint.Antialiasing)
            q.scale(dpr, dpr)
            q.translate(area.center().x() - frame.center().x() * s, area.center().y() - frame.center().y() * s)
            q.scale(s, s)
            q.fillPath(shape_path(shape), color)
            q.end()
            return img

        def cut(img: QImage, mask: QImage, mode) -> QImage:
            q = QPainter(img)
            q.setCompositionMode(mode)
            q.drawImage(0, 0, mask)
            q.end()
            return img

        ca, cb = colors()
        both = QColor(theme.tokens().text)
        both.setAlpha(110)
        out = QPainter.CompositionMode.CompositionMode_DestinationOut
        keep = QPainter.CompositionMode.CompositionMode_DestinationIn
        mask_a, mask_b = layer(self.a, ca), layer(self.b, cb)
        for img in (cut(layer(self.a, ca), mask_b, out), cut(layer(self.b, cb), mask_a, out),
                    cut(layer(self.a, both), mask_b, keep)):
            img.setDevicePixelRatio(dpr)
            p.drawImage(0, 0, img)


class SourcePicker(QFrame):
    """เลือกรูปหนึ่งรูป จากชุดนี้หรือจากไฟล์ที่เปิด (เปิดได้หลายไฟล์ สลับได้)"""
    changed = Signal()

    def __init__(self, letter: str, project: Project, color: QColor, parent=None):
        super().__init__(parent)
        styled(self, card=True)
        self.project = project
        self.color = color
        self.sources: list[tuple[str, list[compare.Shape], bool]] = []   # (ชื่อ, รูป, เป็นชุดนี้ไหม)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        head = QHBoxLayout()
        badge = QLabel(letter)
        badge.setFixedSize(24, 24)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(f'background: {color.name()}; color: white; border-radius: 12px; font-weight: 700;')
        head.addWidget(badge)
        self.source = QComboBox()
        self.source.currentIndexChanged.connect(self._source_changed)
        head.addWidget(self.source, 1)
        open_btn = QToolButton()
        theme.bind(open_btn, 'folder-open', 'muted')
        open_btn.setToolTip('เปิดไฟล์ฟอนต์ selection.json SVG หรือ zip มาเทียบ')
        open_btn.clicked.connect(self.pick_file)
        head.addWidget(open_btn)
        layout.addLayout(head)
        self.search = styled(QLineEdit(), search=True)
        self.search.setPlaceholderText('ค้นหาชื่อ')
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.list = QListWidget()
        self.list.setIconSize(QSize(24, 24))
        self.list.setUniformItemSizes(True)
        self.list.currentRowChanged.connect(lambda _r: self.changed.emit())
        layout.addWidget(self.list, 1)
        self.add_source('ชุดนี้', compare.from_project(project), True)

    # ------------------------------------------------------------ แหล่งรูป

    def add_source(self, label: str, shapes: list[compare.Shape], own: bool = False) -> None:
        for i, (name, _s, _own) in enumerate(self.sources):
            if name == label:                    # เปิดไฟล์เดิมซ้ำ = ใช้รายการใหม่แทน
                self.sources[i] = (label, shapes, own)
                if self.source.currentIndex() == i:
                    self._source_changed(i)
                else:
                    self.source.setCurrentIndex(i)
                return
        self.sources.append((label, shapes, own))
        self.source.addItem(theme.icon('layers' if own else 'folder', 'muted'), label)
        self.source.setItemData(len(self.sources) - 1, label, Qt.ItemDataRole.ToolTipRole)
        self.source.setCurrentIndex(len(self.sources) - 1)

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'เปิดไฟล์มาเทียบ', str(Path.home()), FILE_FILTER)
        if path:
            self.load_file(Path(path))

    def load_file(self, path: Path) -> bool:
        try:
            shapes = compare.load_shapes(path, self.project.height)
        except (OSError, ValueError, ImportError) as e:
            self.list.clear()
            self.list.addItem(f'เปิดไม่ได้: {e}')
            return False
        self.add_source(str(path).replace(str(Path.home()), '~'), shapes)
        return True

    def _source_changed(self, index: int):
        self.list.blockSignals(True)
        self.list.clear()
        if 0 <= index < len(self.sources):
            dpr = self.devicePixelRatioF()
            text = theme.color('text')
            for shape in self.sources[index][1]:
                item = QListWidgetItem(shape.label)
                item.setIcon(shape_pixmap(shape, 24, self.project.height, text, dpr))
                item.setData(SOURCE_ROLE, shape)
                item.setToolTip(', '.join(shape.names) + (f'  \\{shape.code:x}' if shape.code is not None else ''))
                self.list.addItem(item)
        self.list.blockSignals(False)
        self._filter(self.search.text())
        if self.list.count():
            self.list.setCurrentRow(0)
        self.changed.emit()

    def _filter(self, text: str):
        words = text.lower().split()
        for row in range(self.list.count()):
            item = self.list.item(row)
            shape = item.data(SOURCE_ROLE)
            hay = ' '.join([item.text(), *(shape.names if shape else [])]).lower()
            item.setHidden(not all(w in hay for w in words))

    # ------------------------------------------------------------ เลือก

    def current(self) -> compare.Shape | None:
        item = self.list.currentItem()
        return item.data(SOURCE_ROLE) if item is not None else None

    def is_own(self) -> bool:
        index = self.source.currentIndex()
        return 0 <= index < len(self.sources) and self.sources[index][2]

    def select(self, match) -> bool:
        """เลือกรูปแรกที่ match(shape) เป็นจริง"""
        for row in range(self.list.count()):
            shape = self.list.item(row).data(SOURCE_ROLE)
            if shape is not None and match(shape):
                self.list.item(row).setHidden(False)
                self.list.setCurrentRow(row)
                self.list.scrollToItem(self.list.item(row), QAbstractItemView.ScrollHint.PositionAtCenter)
                return True
        return False

    def reload_own(self):
        """อ่านรูปจากชุดนี้ใหม่ (หลังปรับรูป) โดยเลือกตัวเดิมไว้"""
        keep = self.current()
        for i, (label, _s, own) in enumerate(self.sources):
            if own:
                self.sources[i] = (label, compare.from_project(self.project), True)
                if self.source.currentIndex() == i:
                    self._source_changed(i)
        if keep is not None and keep.code is not None and self.is_own():
            self.select(lambda s: s.code == keep.code)


class CompareDialog(QDialog):
    """apply(code, icon_paths) -> bool: เปลี่ยนรูปไอคอนในชุดผ่านหน้าต่างหลัก (เก็บประวัติย้อนกลับ)
    undo(): ย้อนการเปลี่ยนล่าสุดของหน้าต่างหลัก"""

    def __init__(self, parent, project: Project, codes: list[int] | None = None, reference: str = '',
                 apply=None, undo=None):
        super().__init__(parent)
        self.setWindowTitle('เปรียบเทียบรูป')
        self.resize(1180, 760)
        self.project = project
        self.apply_cb, self.undo_cb = apply, undo
        self.applied = 0
        self.job = None
        self.rows: list[tuple] = []
        self.set_source: tuple[str, list[compare.Shape]] | None = None
        m = project.metrics
        self.baseline = m.ascent / m.scale

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(styled(QLabel('เปรียบเทียบรูป'), role='h2'))
        top.addSpacing(12)
        self.tab_pair = self._chip('ทีละคู่', 'git-compare')
        self.tab_set = self._chip('ทั้งชุด', 'layout-grid')
        self.tab_pair.setChecked(True)
        top.addWidget(self.tab_pair)
        top.addWidget(self.tab_set)
        top.addStretch()
        root.addLayout(top)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._pair_page())
        self.pages.addWidget(self._set_page(reference))
        self.tab_pair.toggled.connect(lambda on: on and self.pages.setCurrentIndex(0))
        self.tab_set.toggled.connect(lambda on: on and self.pages.setCurrentIndex(1))
        root.addWidget(self.pages, 1)
        buttons = QHBoxLayout()
        buttons.addStretch()
        close = QPushButton('ปิด')
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        root.addLayout(buttons)

        if codes:
            self.picker_a.select(lambda s: s.code == codes[0])
            if len(codes) > 1:
                self.picker_b.select(lambda s: s.code == codes[1])
        self.remeasure()

    @staticmethod
    def _chip(text: str, icon_name: str) -> QToolButton:
        chip = styled(QToolButton(), chip=True)
        chip.setText(text)
        theme.bind(chip, icon_name, 'muted')
        chip.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        chip.setCheckable(True)
        chip.setAutoExclusive(True)
        return chip

    # ------------------------------------------------------------ ทีละคู่

    def _pair_page(self) -> QWidget:
        page = QWidget()
        row = QHBoxLayout(page)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        ca, cb = colors()
        pickers = QVBoxLayout()
        pickers.setSpacing(12)
        self.picker_a = SourcePicker('A', self.project, ca)
        self.picker_b = SourcePicker('B', self.project, cb)
        for picker in (self.picker_a, self.picker_b):
            picker.setFixedWidth(270)
            picker.changed.connect(self.remeasure)
            pickers.addWidget(picker, 1)
        row.addLayout(pickers)

        middle = styled(QFrame(), card=True)
        mid = QVBoxLayout(middle)
        mid.setContentsMargins(14, 14, 14, 14)
        modes = QHBoxLayout()
        self.mode_chips = {}
        for key, text, icon_name in (('overlay', 'ซ้อนกัน', 'layers'), ('diff', 'ส่วนต่าง', 'contrast'),
                                     ('side', 'ข้างกัน', 'columns-2')):
            chip = self._chip(text, icon_name)
            chip.toggled.connect(lambda on, k=key: on and (self.view.set_mode(k), self._legend()))
            modes.addWidget(chip)
            self.mode_chips[key] = chip
        modes.addStretch()
        self.boxes = QCheckBox('กรอบรูปและจุดกึ่งกลาง')
        self.boxes.setChecked(True)
        modes.addWidget(self.boxes)
        swap = QToolButton()
        theme.bind(swap, 'arrow-right-left', 'muted')
        swap.setToolTip('สลับ A กับ B')
        swap.clicked.connect(self.swap)
        modes.addWidget(swap)
        mid.addLayout(modes)
        self.view = OverlayView()
        self.boxes.toggled.connect(self.view.set_boxes)
        mid.addWidget(self.view, 1)
        self.legend = styled(QLabel(), role='caption')
        self.legend.setWordWrap(True)
        mid.addWidget(self.legend)
        self.mode_chips['overlay'].setChecked(True)
        row.addWidget(middle, 1)

        side = styled(QFrame(), card=True)
        side.setFixedWidth(330)
        info = QVBoxLayout(side)
        info.setContentsMargins(14, 14, 14, 14)
        info.setSpacing(8)
        info.addWidget(styled(QLabel('ผลเทียบ'), role='h3'))
        self.verdict = QLabel()
        info.addWidget(self.verdict, 0, Qt.AlignmentFlag.AlignLeft)
        self.result_lines = []
        for _ in range(5):
            line = QHBoxLayout()
            mark = QLabel()
            mark.setFixedWidth(20)
            text = QLabel()
            text.setWordWrap(True)
            line.addWidget(mark, 0, Qt.AlignmentFlag.AlignTop)
            line.addWidget(text, 1)
            info.addLayout(line)
            self.result_lines.append((mark, text))
        info.addSpacing(10)
        info.addWidget(styled(QLabel('ปรับ A ให้ตรงกับ B'), role='h3'))
        self.fit_mode = QComboBox()
        for key, text in (('both', 'ขนาดและตำแหน่ง'), ('size', 'เฉพาะขนาด (คงกึ่งกลางเดิม)'),
                          ('position', 'เฉพาะตำแหน่ง (คงขนาดเดิม)')):
            self.fit_mode.addItem(text, key)
        info.addWidget(self.fit_mode)
        self.keep_aspect = QCheckBox('รักษาสัดส่วน (ไม่บิดรูป)')
        self.keep_aspect.setChecked(True)
        self.keep_aspect.setToolTip('ย่อขยายเท่ากันทั้งสองแกน ให้ด้านที่ยาวกว่าเท่ากับ B\n'
                                    'ไม่เลือก = ยืดกว้างและสูงแยกกันให้กรอบรูปเท่ากับ B พอดี')
        info.addWidget(self.keep_aspect)
        fit_row = QHBoxLayout()
        self.fit_btn = styled(QPushButton('ปรับ A'), primary=True)
        theme.bind(self.fit_btn, 'scaling', 'on_accent')
        self.fit_btn.clicked.connect(self.fit_a)
        self.undo_btn = QPushButton('ย้อนกลับ')
        theme.bind(self.undo_btn, 'undo-2')
        self.undo_btn.clicked.connect(self.undo_fit)
        fit_row.addWidget(self.fit_btn)
        fit_row.addWidget(self.undo_btn)
        fit_row.addStretch()
        info.addLayout(fit_row)
        self.fit_note = styled(QLabel(), role='caption')
        self.fit_note.setWordWrap(True)
        info.addWidget(self.fit_note)
        info.addStretch()
        row.addWidget(side)
        return page

    def swap(self):
        a, b = self.picker_a.current(), self.picker_b.current()
        if a is None or b is None:
            return
        # สลับได้เฉพาะรูปที่มีในทั้งสองฝั่ง: เปิดแหล่งของอีกฝั่งเพิ่ม แล้วเลือก
        for picker, other, shape in ((self.picker_a, self.picker_b, b), (self.picker_b, self.picker_a, a)):
            label, shapes, own = other.sources[other.source.currentIndex()]
            picker.blockSignals(True)
            if own:
                picker.source.setCurrentIndex(0)
            else:
                picker.add_source(label, shapes)
            picker.select(lambda s, target=shape: s is target or (own and s.code == target.code))
            picker.blockSignals(False)
        self.remeasure()

    def _legend(self):
        a, b = self.view.a, self.view.b
        ca, cb = colors()
        self.legend.setText(
            f'<span style="color:{ca.name()}">■</span> A: {a.label if a else "—"} &nbsp; '
            f'<span style="color:{cb.name()}">■</span> B: {b.label if b else "—"} &nbsp; '
            f'<span style="color:{theme.tokens().warning}">┅</span> เส้นฐาน · กรอบจาง = กรอบตัวอักษร'
            + (' · ส่วนต่าง: สี A = มีแค่ใน A, สี B = มีแค่ใน B, เทา = ทับกัน' if self.view.mode == 'diff' else ''))

    def remeasure(self):
        a, b = self.picker_a.current(), self.picker_b.current()
        self.view.set_shapes(a, b, self.project.height, self.baseline)
        self._legend()
        self.metrics = None
        if a is None or b is None:
            self.verdict.clear()
            for mark, text in self.result_lines:
                mark.clear()
                text.clear()
            self.fit_btn.setEnabled(False)
            self._sync_undo()
            return
        try:
            self.metrics = compare.measure(a, b)
        except Exception as e:       # path แปลก ๆ จากไฟล์ภายนอก — แจ้งแทนการปิดหน้าต่าง
            self.verdict.setText(f'วัดไม่ได้: {e}')
            styled(self.verdict, role='bad')
            return
        m = self.metrics
        good = m.fits and m.same_size and m.same_position
        self.verdict.setText('ซ้อนทับกันพอดี' if good else 'ไม่ตรงกัน')
        styled(self.verdict, role='ok' if good else 'bad')
        t = theme.tokens()
        for (mark, text), (ok, line) in zip(self.result_lines, m.summary()):
            mark.setText('✓' if ok else '✕')
            mark.setStyleSheet(f'color: {t.success if ok else t.danger}; font-weight: 700;')
            text.setText(line)
        own = self.picker_a.is_own() and a.code is not None and self.apply_cb is not None
        self.fit_btn.setEnabled(own and m.a_box is not None and m.b_box is not None)
        self.fit_btn.setToolTip('' if own else 'ปรับได้เฉพาะเมื่อ A เป็นไอคอนในชุดนี้')
        self._sync_undo()

    def _sync_undo(self):
        self.undo_btn.setEnabled(self.applied > 0 and self.undo_cb is not None)

    def fit_a(self):
        a, b = self.picker_a.current(), self.picker_b.current()
        if a is None or b is None or a.code is None or self.apply_cb is None:
            return
        try:
            fitted = compare.fit(a, b, self.fit_mode.currentData(), self.keep_aspect.isChecked())
        except ValueError as e:
            self.fit_note.setText(str(e))
            return
        if not self.apply_cb(a.code, compare.to_icon_paths(fitted)):
            self.fit_note.setText('ใช้รูปที่ปรับไม่ได้')
            return
        self.applied += 1
        self.fit_note.setText(f'ปรับ {a.label} แล้ว — กด "ย้อนกลับ" ที่นี่หรือ Ctrl+Z ในหน้าต่างหลักเพื่อยกเลิก')
        self.picker_a.reload_own()
        if self.picker_b.is_own():
            self.picker_b.reload_own()
        self.remeasure()

    def undo_fit(self):
        if self.applied <= 0 or self.undo_cb is None:
            return
        self.undo_cb()
        self.applied -= 1
        self.fit_note.setText('ย้อนการปรับแล้ว')
        self.picker_a.reload_own()
        if self.picker_b.is_own():
            self.picker_b.reload_own()
        self.remeasure()

    # ------------------------------------------------------------ ทั้งชุด

    def _set_page(self, reference: str) -> QWidget:
        page = styled(QFrame(), card=True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        hint = styled(QLabel('เทียบทุกไอคอนในชุดนี้กับฟอนต์หรือชุดไอคอนอื่น — เช่นฟอนต์ที่ใช้อยู่บนเว็บ '
                             'หรือชุดเวอร์ชันก่อน ตัวที่ต่างมากสุดขึ้นก่อน คลิกแถวเพื่อดูเทียบทีละคู่'), role='muted')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        row = QHBoxLayout()
        row.addWidget(QLabel('เทียบกับ'))
        self.set_path = QLineEdit(reference)
        self.set_path.setPlaceholderText('ไฟล์ฟอนต์ (.ttf .woff2) selection.json หรือ zip')
        row.addWidget(self.set_path, 1)
        pick = QPushButton('เลือก…')
        theme.bind(pick, 'folder-open')
        pick.clicked.connect(self._pick_set)
        row.addWidget(pick)
        self.by = QComboBox()
        self.by.addItem('จับคู่ด้วย codepoint', 'code')
        self.by.addItem('จับคู่ด้วยชื่อ', 'name')
        row.addWidget(self.by)
        self.run_btn = styled(QPushButton('เทียบ'), primary=True)
        theme.bind(self.run_btn, 'git-compare', 'on_accent')
        self.run_btn.clicked.connect(self.start_set)
        row.addWidget(self.run_btn)
        layout.addLayout(row)
        self.progress = QProgressBar()
        self.progress.hide()
        layout.addWidget(self.progress)
        status_row = QHBoxLayout()
        self.set_status = styled(QLabel(), role='muted')
        self.set_status.setWordWrap(True)
        status_row.addWidget(self.set_status, 1)
        self.only_bad = QCheckBox('เฉพาะที่ไม่ตรง')
        self.only_bad.setChecked(True)
        self.only_bad.toggled.connect(lambda _on: self._fill_table())
        status_row.addWidget(self.only_bad)
        layout.addLayout(status_row)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(['', 'ไอคอน', 'ซ้อนทับ', 'ขนาด (B − A)', 'ตำแหน่ง (B − A)', 'น้ำหนักภาพ'])
        self.table.verticalHeader().hide()
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setIconSize(QSize(56, 24))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.cellDoubleClicked.connect(lambda r, _c: self.open_row(r))
        self.table.cellClicked.connect(lambda r, _c: self.open_row(r))
        layout.addWidget(self.table, 1)
        return page

    def _pick_set(self):
        start = self.set_path.text() or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, 'เลือกฟอนต์หรือชุดไอคอน', start, FILE_FILTER)
        if path:
            self.set_path.setText(path)

    def start_set(self):
        from .ai_dialogs import Job
        path = Path(self.set_path.text().strip()).expanduser()
        if not path.exists():
            self.set_status.setText('ไม่พบไฟล์')
            return
        ours = compare.from_project(self.project)
        by, height = self.by.currentData(), self.project.height

        def work(progress):
            theirs = compare.load_shapes(path, height)
            return path, theirs, compare.compare_sets(ours, theirs, by, progress)

        self.run_btn.setEnabled(False)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.set_status.setText('กำลังเทียบ…')
        self.job = Job(work, self)
        self.job.progress.connect(lambda n, total: (self.progress.setRange(0, total), self.progress.setValue(n)))
        self.job.done.connect(self._set_done)
        self.job.failed.connect(self._set_failed)
        self.job.start()

    def _set_failed(self, text: str):
        self.run_btn.setEnabled(True)
        self.progress.hide()
        self.set_status.setText(f'เทียบไม่ได้: {text}')

    def _set_done(self, result):
        path, theirs, rows = result
        self.run_btn.setEnabled(True)
        self.progress.hide()
        label = str(path).replace(str(Path.home()), '~')
        self.set_source = (label, theirs)
        self.rows = rows
        good = sum(1 for _a, _b, m in rows if m.fits and m.same_size and m.same_position)
        ours = len(self.project.icons)
        by = self.by.currentData()
        matched_b = {id(b) for _a, b, _m in rows}
        parts = [f'เทียบได้ {len(rows)} คู่', f'ซ้อนทับพอดี {good}', f'ไม่ตรง {len(rows) - good}']
        if ours - len(rows):
            parts.append(f'ไม่มีคู่ในไฟล์ {ours - len(rows)}')
        extra = sum(1 for s in theirs if id(s) not in matched_b)
        if extra:
            parts.append(f'มีในไฟล์แต่ไม่มีในชุด {extra}')
        self.set_status.setText(' · '.join(parts) + f'  (จับคู่ด้วย{"ชื่อ" if by == "name" else " codepoint"})')
        self._fill_table()

    def _fill_table(self):
        rows = [(n, r) for n, r in enumerate(self.rows)
                if not (self.only_bad.isChecked() and r[2].fits and r[2].same_size and r[2].same_position)]
        t = theme.tokens()
        ca, cb = colors()
        dpr = self.devicePixelRatioF()
        self.table.setRowCount(len(rows))
        for i, (n, (a, b, m)) in enumerate(rows):
            pm = QPixmap(round(56 * dpr), round(24 * dpr))
            pm.setDevicePixelRatio(dpr)
            pm.fill(Qt.GlobalColor.transparent)
            p = QPainter(pm)
            p.drawPixmap(0, 0, shape_pixmap(a, 24, self.project.height, ca, dpr))
            p.drawPixmap(32, 0, shape_pixmap(b, 24, self.project.height, cb, dpr))
            p.end()
            first = QTableWidgetItem()
            first.setIcon(pm)
            first.setData(Qt.ItemDataRole.UserRole, n)
            name = a.label if a.label.endswith(b.label) or b.label in a.names else f'{a.label}  ↔  {b.label}'
            (dw, dh), (dx, dy) = m.size_delta, m.offset
            cells = [first, QTableWidgetItem(name), QTableWidgetItem(f'{m.iou:.1%}'),
                     QTableWidgetItem(f'{"✓" if m.same_size else "✕"}  {compare.signed(dw)}, {compare.signed(dh)}'),
                     QTableWidgetItem(f'{"✓" if m.same_position else "✕"}  {compare.signed(dx)}, {compare.signed(dy)}'),
                     QTableWidgetItem(f'{m.weight_ratio:.0%}')]
            cells[2].setForeground(QColor(t.success if m.fits else t.danger))
            cells[3].setForeground(QColor(t.text if m.same_size else t.danger))
            cells[4].setForeground(QColor(t.text if m.same_position else t.danger))
            for col, cell in enumerate(cells):
                if col >= 2:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.table.setItem(i, col, cell)
        self.table.resizeRowsToContents()

    def open_row(self, row: int):
        item = self.table.item(row, 0)
        if item is None or self.set_source is None:
            return
        a, b, _m = self.rows[item.data(Qt.ItemDataRole.UserRole)]
        label, theirs = self.set_source
        self.picker_a.source.setCurrentIndex(0)
        self.picker_a.select(lambda s: s.code == a.code)
        self.picker_b.add_source(label, theirs)
        self.picker_b.select(lambda s: s is b)
        self.tab_pair.setChecked(True)
        self.remeasure()
