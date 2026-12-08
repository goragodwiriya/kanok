"""ส่วนประกอบหน้าจอ: วาดไอคอน, โมเดลรายการไอคอน, ตัวกรอง, ตัวอย่างขนาดใหญ่ และแผงรายละเอียด

path ใน selection.json ใช้แกน y ชี้ลงแบบเดียวกับ Qt จึงวาดลง QPainterPath ได้ตรง ๆ (fill แบบ nonzero)
"""
from __future__ import annotations

from fontTools.pens.qtPen import QtPen
from fontTools.svgLib.path import parse_path
from PySide6.QtCore import (QAbstractListModel, QModelIndex, QPointF, QRectF, QSize, QSortFilterProxyModel, Qt,
                            Signal)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton,
                               QStyle, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from . import theme
from .project import Icon, Project
from .scanner import Usage
from .theme import styled

CODE_ROLE = Qt.ItemDataRole.UserRole + 1
SEARCH_ROLE = Qt.ItemDataRole.UserRole + 2
USAGE_ROLE = Qt.ItemDataRole.UserRole + 3

SAMPLE_SIZES = (16, 24, 32, 48)


def text_color() -> QColor:
    return QGuiApplication.palette().color(QPalette.ColorRole.Text)


def icon_path(icon: Icon) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.WindingFill)
    pen = QtPen(None, path)
    for d in icon.paths:
        parse_path(d, pen)
    return path


def em_box(project: Project, icon: Icon) -> QRectF:
    """กรอบ em ของไอคอนในพิกัดไอคอน ตรงกับที่ฟอนต์วาดจริง (รวมการเลื่อนตาม grid)"""
    shift = project.baseline_shift(icon.grid) / project.metrics.scale
    return QRectF(0, -shift, icon.width, project.height)


def baseline_y(project: Project, icon: Icon) -> float:
    m = project.metrics
    return m.ascent / m.scale - project.baseline_shift(icon.grid) / m.scale


def render(project: Project, icon: Icon, size: int, color: QColor | None = None, dpr: float = 1.0) -> QPixmap:
    """ไอคอนขนาด size×size พิกเซล วางกรอบ em ไว้กลาง — แบบเดียวกับที่ตัวอักษรขนาดนั้นแสดง"""
    pm = QPixmap(round(size * dpr), round(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    box = em_box(project, icon)
    s = size / max(box.width(), box.height())
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate((size - box.width() * s) / 2, (size - box.height() * s) / 2)
    p.scale(s, s)
    p.translate(-box.x(), -box.y())
    p.fillPath(icon_path(icon), color or text_color())
    p.end()
    return pm


class IconModel(QAbstractListModel):
    """รายการไอคอนของชุดที่เปิดอยู่ — Icon ห่อ dict ของ selection.json จึงเห็นการแก้ชื่อทันที"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Project | None = None
        self.icons: list[Icon] = []
        self.usage: Usage | None = None
        self.thumb = 40
        self._cache: dict[tuple, QPixmap] = {}

    def set_project(self, project: Project | None) -> None:
        self.beginResetModel()
        self.project = project
        self.icons = project.icons if project else []
        self.usage = None
        self._cache.clear()
        self.endResetModel()

    def reload(self) -> None:
        """หลังเพิ่ม/ลบไอคอน หรือย้อนกลับ"""
        self.beginResetModel()
        self.icons = self.project.icons if self.project else []
        self.endResetModel()

    def set_usage(self, usage: Usage | None) -> None:
        self.usage = usage
        if self.icons:
            self.dataChanged.emit(self.index(0), self.index(len(self.icons) - 1))

    def reload_pixmaps(self) -> None:
        """วาดภาพไอคอนใหม่ (เปลี่ยนขนาดในตาราง หรือเปลี่ยนธีม)"""
        self._cache.clear()
        if self.icons:
            self.dataChanged.emit(self.index(0), self.index(len(self.icons) - 1))

    def refresh_code(self, code: int) -> None:
        row = self.row_of(code)
        if row >= 0:
            self.dataChanged.emit(self.index(row), self.index(row))

    def row_of(self, code: int) -> int:
        return next((i for i, icon in enumerate(self.icons) if icon.code == code), -1)

    def usage_of(self, icon: Icon) -> int | None:
        return None if self.usage is None else self.usage.count(icon.names, icon.code)

    def pixmap(self, icon: Icon, size: int) -> QPixmap:
        key = (icon.code, size, tuple(icon.paths), icon.width, icon.grid)
        pm = self._cache.get(key)
        if pm is None:
            dpr = QGuiApplication.primaryScreen().devicePixelRatio() if QGuiApplication.primaryScreen() else 1.0
            pm = self._cache[key] = render(self.project, icon, size, dpr=dpr)
        return pm

    def rowCount(self, parent=QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self.icons)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self.icons):
            return None
        icon = self.icons[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return icon.name
        if role == Qt.ItemDataRole.DecorationRole:
            return self.pixmap(icon, self.thumb)
        if role == Qt.ItemDataRole.ToolTipRole:
            tip = f'{", ".join(self.project.prefix + n for n in icon.names)}\n\\{icon.code:x}'
            used = self.usage_of(icon)
            if used is not None:
                tip += f'\nใช้ {used} ที่' if used else '\nไม่พบที่ใช้'
            return tip
        if role == CODE_ROLE:
            return icon.code
        if role == SEARCH_ROLE:
            return ' '.join([*icon.names, *icon.tags, f'{icon.code:x}']).lower()
        if role == USAGE_ROLE:
            return self.usage_of(icon)
        return None


class IconFilter(QSortFilterProxyModel):
    """ค้นจากชื่อ แท็ก codepoint และกรองตามการใช้งาน (หลังสแกน)"""
    MODES = ('all', 'unused', 'used')

    def __init__(self, parent=None):
        super().__init__(parent)
        self.text = ''
        self.mode = 'all'

    def _change(self, apply) -> None:
        if hasattr(self, 'beginFilterChange'):      # Qt 6.10+ (invalidateFilter เลิกใช้)
            self.beginFilterChange()
            apply()
            self.endFilterChange()
        else:
            apply()
            self.invalidateFilter()

    def set_text(self, text: str) -> None:
        self._change(lambda: setattr(self, 'text', text.strip().lower().lstrip('\\')))

    def set_mode(self, mode: str) -> None:
        self._change(lambda: setattr(self, 'mode', mode))

    def filterAcceptsRow(self, row, parent) -> bool:
        index = self.sourceModel().index(row, 0, parent)
        if self.text and self.text not in index.data(SEARCH_ROLE):
            return False
        used = index.data(USAGE_ROLE)
        if self.mode == 'unused' and used is not None and used > 0:
            return False
        if self.mode == 'used' and used is not None and used == 0:
            return False
        return True


class IconDelegate(QStyledItemDelegate):
    """การ์ดไอคอน: พื้นโค้ง (ชี้ = เทา, เลือก = สีหลักอ่อน + ขอบ) ไอคอนกลาง ชื่อใต้ และจำนวนที่ใช้มุมขวาบน"""

    def paint(self, painter, option, index):
        t = theme.tokens()
        state = option.state
        selected = bool(state & QStyle.StateFlag.State_Selected)
        hover = bool(state & QStyle.StateFlag.State_MouseOver)
        rect = QRectF(option.rect).adjusted(4, 4, -4, -4)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if selected or hover:
            path = QPainterPath()
            path.addRoundedRect(rect, 12, 12)
            painter.fillPath(path, QColor(t.accent_soft if selected else t.sunken))
            if selected:
                painter.setPen(QPen(QColor(t.accent), 1.5))
                painter.drawPath(path)
        pm = index.data(Qt.ItemDataRole.DecorationRole)
        if pm is not None:
            size = pm.deviceIndependentSize()
            x = rect.center().x() - size.width() / 2
            y = rect.top() + max(10.0, (rect.height() - 28 - size.height()) / 2)
            painter.drawPixmap(QPointF(x, y), pm)
        font = QFont(option.font)
        font.setPointSizeF(font.pointSizeF() * 0.9)
        painter.setFont(font)
        painter.setPen(QColor(t.accent if selected else t.muted))
        text_rect = QRectF(rect.left() + 6, rect.bottom() - 24, rect.width() - 12, 20)
        name = painter.fontMetrics().elidedText(index.data(Qt.ItemDataRole.DisplayRole) or '',
                                                Qt.TextElideMode.ElideMiddle, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter, name)
        used = index.data(USAGE_ROLE)
        if used is not None:
            label = str(used) if used < 1000 else '999+'
            small = QFont(option.font)
            small.setPointSizeF(font.pointSizeF() * 0.85)
            small.setWeight(QFont.Weight.DemiBold)
            painter.setFont(small)
            w = painter.fontMetrics().horizontalAdvance(label) + 12
            pill = QRectF(rect.right() - w - 6, rect.top() + 6, w, 16)
            back = QPainterPath()
            back.addRoundedRect(pill, 8, 8)
            color = QColor(t.warning if used == 0 else t.success)
            soft = QColor(color)
            soft.setAlpha(36)
            painter.fillPath(back, soft)
            painter.setPen(color)
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, label)
        painter.restore()

    def sizeHint(self, option, index):
        view = self.parent()
        return view.gridSize() if hasattr(view, 'gridSize') else QSize(104, 96)


class GlyphPreview(QWidget):
    """ไอคอนขนาดใหญ่ พร้อมกรอบ em (เส้นจาง) และเส้นฐาน (เส้นประ) — ดูว่าวางระดับเดียวกับตัวอักษรหรือไม่"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 220)
        self.project: Project | None = None
        self.icon: Icon | None = None
        self.message = 'เลือกไอคอน'

    def show_icon(self, project: Project | None, icon: Icon | None, message: str = 'เลือกไอคอน') -> None:
        self.project, self.icon, self.message = project, icon, message
        self.update()

    def paintEvent(self, event):
        t = theme.tokens()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        back = QPainterPath()
        back.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.fillPath(back, QColor(t.sunken))
        if self.icon is None or self.project is None:
            p.setPen(QColor(t.faint))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        box = em_box(self.project, self.icon)
        area = QRectF(self.rect()).adjusted(28, 28, -28, -28)
        s = min(area.width() / box.width(), area.height() / box.height())
        p.translate(area.center().x() - box.center().x() * s, area.center().y() - box.center().y() * s)
        p.scale(s, s)
        p.setPen(QPen(QColor(t.strong), 0))
        p.drawRect(box)
        p.setPen(QPen(QColor(t.warning), 0, Qt.PenStyle.DashLine))
        y = baseline_y(self.project, self.icon)
        p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
        p.fillPath(icon_path(self.icon), QColor(t.text))


def _heading(text: str) -> QLabel:
    return styled(QLabel(text), role='h3')


class DetailsPanel(QWidget):
    """รายละเอียดไอคอนที่เลือก — แก้ชื่อคลาสและแท็กได้ codepoint แก้ไม่ได้ (เปลี่ยนแล้วหน้าเว็บที่อ้างอยู่พัง)"""
    names_edited = Signal(int, list)
    tags_edited = Signal(int, list)
    hit_activated = Signal(object)          # scanner.Hit
    edit_requested = Signal(int)            # codepoint ที่จะเปิดตัวแก้รูป
    pixel_requested = Signal(int)           # codepoint ที่จะเปิดตัววาดแบบพิกเซล

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Project | None = None
        self.icon: Icon | None = None

        card = styled(QFrame(), card=True)
        body = QVBoxLayout(card)
        body.setContentsMargins(16, 16, 16, 16)
        body.setSpacing(10)

        self.preview = GlyphPreview()
        body.addWidget(self.preview)

        samples = QHBoxLayout()
        samples.setSpacing(6)
        self.sample_labels = []
        for size in SAMPLE_SIZES:
            label = QLabel()
            label.setFixedSize(size + 10, 54)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            label.setToolTip(f'{size}px')
            samples.addWidget(label)
            self.sample_labels.append(label)
        samples.addStretch()
        self.edit_button = styled(QPushButton('แก้รูป'), primary=True)
        theme.bind(self.edit_button, 'pen-tool', 'on_accent')
        self.edit_button.setToolTip('เปิดตัวแก้รูป (Ctrl+E หรือดับเบิลคลิกไอคอน)')
        self.edit_button.clicked.connect(lambda: self.icon and self.edit_requested.emit(self.icon.code))
        self.pixel_button = QToolButton()
        theme.bind(self.pixel_button, 'grid-3x3')
        self.pixel_button.setIconSize(QSize(20, 20))
        self.pixel_button.setToolTip('แก้แบบพิกเซล (ทดลอง) — วาดเป็นช่อง ๆ แล้วแปลงเป็นเส้นให้เอง')
        self.pixel_button.clicked.connect(lambda: self.icon and self.pixel_requested.emit(self.icon.code))
        samples.addWidget(self.pixel_button, 0, Qt.AlignmentFlag.AlignBottom)
        samples.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignBottom)
        body.addLayout(samples)

        title_row = QHBoxLayout()
        title_row.setSpacing(6)
        self.title = styled(QLabel(), role='h2')
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code = styled(QLabel(), role='code')
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code.setToolTip('codepoint ของไอคอนเดิมแก้ไม่ได้ — หน้าเว็บและ CSS ที่อ้างค่านี้จะพัง')
        copy_class = QToolButton()
        theme.bind(copy_class, 'clipboard-copy', 'muted')
        copy_class.setToolTip('คัดลอกคลาส CSS')
        copy_class.clicked.connect(lambda: self._copy(f'{self.project.prefix}{self.icon.name}'))
        copy_code = QToolButton()
        theme.bind(copy_code, 'hash', 'muted')
        copy_code.setToolTip('คัดลอก codepoint')
        copy_code.clicked.connect(lambda: self._copy(f'\\{self.icon.code:x}'))
        title_row.addWidget(self.title, 1)
        title_row.addWidget(self.code)
        title_row.addWidget(copy_class)
        title_row.addWidget(copy_code)
        body.addLayout(title_row)
        self.size_info = styled(QLabel(), role='caption')
        body.addWidget(self.size_info)

        self.names = QLineEdit()
        self.names.setPlaceholderText('ชื่อหลัก, ชื่อเรียกแทน')
        self.names.setToolTip('ชื่อแรกเป็นชื่อหลัก ชื่อถัดไปเป็นชื่อเรียกแทน (คั่นด้วย ,)\n'
                              'ทุกชื่อเป็นคลาส CSS ที่แสดงรูปเดียวกัน')
        self.names.editingFinished.connect(self._names_done)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText('คำค้น คั่นด้วย ,')
        self.tags.editingFinished.connect(self._tags_done)
        body.addSpacing(4)
        body.addWidget(_heading('ชื่อคลาส'))
        body.addWidget(self.names)
        body.addWidget(_heading('แท็ก'))
        body.addWidget(self.tags)
        self.source_title = _heading('ที่มา')
        self.source = styled(QLabel(), role='muted')
        self.source.setWordWrap(True)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.addWidget(self.source_title)
        body.addWidget(self.source)

        usage_row = QHBoxLayout()
        usage_row.addWidget(_heading('การใช้งาน'))
        usage_row.addStretch()
        self.usage_pill = styled(QLabel(), role='pill')
        usage_row.addWidget(self.usage_pill)
        body.addSpacing(4)
        body.addLayout(usage_row)
        self.usage_title = styled(QLabel(), role='muted')
        self.usage_title.setWordWrap(True)
        body.addWidget(self.usage_title)
        self.hits = styled(QListWidget(), panel=True)
        self.hits.setMinimumHeight(140)
        self.hits.setToolTip('ดับเบิลคลิกเพื่อเปิดไฟล์')
        self.hits.itemActivated.connect(lambda item: self.hit_activated.emit(item.data(Qt.ItemDataRole.UserRole)))
        body.addWidget(self.hits, 10)
        body.addStretch(1)

        self.fields = [self.names, self.tags, copy_class, copy_code, self.edit_button, self.pixel_button]
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

    def _copy(self, text: str) -> None:
        if self.icon is not None:
            QGuiApplication.clipboard().setText(text)

    def _names_done(self) -> None:
        if self.icon is not None and self.names.isModified():
            self.names.setModified(False)
            self.names_edited.emit(self.icon.code, split_list(self.names.text()))

    def _tags_done(self) -> None:
        if self.icon is not None and self.tags.isModified():
            self.tags.setModified(False)
            self.tags_edited.emit(self.icon.code, split_list(self.tags.text()))

    def show_icons(self, project: Project | None, icons: list[Icon], usage: Usage | None) -> None:
        self.project = project
        self.icon = icons[0] if len(icons) == 1 else None
        for w in self.fields:
            w.setEnabled(self.icon is not None)
        self.code.setVisible(self.icon is not None)     # ป้ายว่างยังมีพื้นเทา — ซ่อนเมื่อไม่ได้เลือกตัวเดียว
        self.hits.clear()
        self.hits.hide()
        if self.icon is None:
            message = f'เลือก {len(icons)} ไอคอน' if icons else 'เลือกไอคอนเพื่อดูรายละเอียด'
            self.preview.show_icon(None, None, message)
            for label in self.sample_labels:
                label.clear()
            for w in (self.names, self.tags):
                w.clear()
            for w in (self.title, self.code, self.size_info, self.source, self.usage_title, self.usage_pill):
                w.clear()
            self.usage_pill.hide()
            self.source_title.hide()
            self.source.hide()
            return
        icon = self.icon
        self.preview.show_icon(project, icon)
        dpr = self.devicePixelRatioF()
        for size, label in zip(SAMPLE_SIZES, self.sample_labels):
            label.setPixmap(render(project, icon, size, dpr=dpr))
        self.title.setText(f'{project.prefix}{icon.name}')
        self.code.setText(f'\\{icon.code:x}')
        self.size_info.setText(f'U+{icon.code:04X}  ·  กว้าง {icon.width:g}  ·  grid {icon.grid or "-"}'
                               + ('  ·  แก้รูปแล้ว' if icon.edited else ''))
        self.names.setText(', '.join(icon.names))
        self.names.setModified(False)
        self.tags.setText(', '.join(icon.tags))
        self.tags.setModified(False)
        source = icon.raw.get('vectorFont', {}).get('source', '')
        self.source.setText(source)
        self.source_title.setVisible(bool(source))
        self.source.setVisible(bool(source))
        self._show_usage(icon, usage)

    def _show_usage(self, icon: Icon, usage: Usage | None) -> None:
        t = theme.tokens()
        if usage is None:
            self.usage_pill.hide()
            self.usage_title.setText('ยังไม่ได้สแกน — กด F5 เพื่อหาว่าไอคอนนี้ถูกใช้ที่ไหน')
            return
        count = usage.count(icon.names, icon.code)
        self.usage_pill.setText(f'{count} ที่')
        self.usage_pill.show()
        if count:
            text = ''
        else:
            text = (f'<span style="color:{t.warning}">ไม่พบที่ใช้</span> — ชื่อที่ประกอบในโค้ด '
                    'และชื่อที่เก็บในฐานข้อมูล สแกนไม่เจอ')
        dynamic = usage.maybe_dynamic(icon.names)
        if dynamic:
            text += ('<br>' if text else '') + (f'<span style="color:{t.warning}">อาจถูกใช้แบบประกอบชื่อในโค้ด: '
                                                + ', '.join(f'{usage.prefix}{d}…' for d in dynamic) + '</span>')
        self.usage_title.setText(text)
        self.usage_title.setVisible(bool(text))
        for hit in usage.hits_for(icon.names, icon.code):
            item = QListWidgetItem(f'{usage.relative(hit.path)}:{hit.line}')
            item.setData(Qt.ItemDataRole.UserRole, hit)
            self.hits.addItem(item)
        if count > self.hits.count():
            self.hits.addItem(f'… และอีก {count - self.hits.count()} ที่')
        self.hits.setVisible(self.hits.count() > 0)


def split_list(text: str) -> list[str]:
    return [t.strip() for t in text.split(',') if t.strip()]


def thumb_grid(thumb: int) -> QSize:
    return QSize(thumb + 60, thumb + 58)
