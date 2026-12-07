"""ส่วนประกอบหน้าจอ: วาดไอคอน, โมเดลรายการไอคอน, ตัวกรอง, ตัวอย่างขนาดใหญ่ และแผงรายละเอียด

path ใน selection.json ใช้แกน y ชี้ลงแบบเดียวกับ Qt จึงวาดลง QPainterPath ได้ตรง ๆ (fill แบบ nonzero)
"""
from __future__ import annotations

from fontTools.pens.qtPen import QtPen
from fontTools.svgLib.path import parse_path
from PySide6.QtCore import (QAbstractListModel, QModelIndex, QPointF, QRectF, QSize, QSortFilterProxyModel, Qt,
                            Signal)
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QStyledItemDelegate, QToolButton, QVBoxLayout, QWidget)

from .project import Icon, Project
from .scanner import Usage

CODE_ROLE = Qt.ItemDataRole.UserRole + 1
SEARCH_ROLE = Qt.ItemDataRole.UserRole + 2
USAGE_ROLE = Qt.ItemDataRole.UserRole + 3

UNUSED = QColor('#e6b84d')
USED = QColor('#7fd38a')
GUIDE = QColor('#e8710a')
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
    """ช่องไอคอน + จำนวนที่ใช้มุมขวาบน (หลังสแกน): เหลือง = ไม่พบที่ใช้"""

    def paint(self, painter, option, index):
        super().paint(painter, option, index)
        used = index.data(USAGE_ROLE)
        if used is None:
            return
        painter.save()
        font = QFont(option.font)
        font.setPointSizeF(max(6.0, font.pointSizeF() * 0.8))
        painter.setFont(font)
        painter.setPen(UNUSED if used == 0 else USED)
        painter.drawText(option.rect.adjusted(4, 2, -5, -2), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
                         str(used) if used < 1000 else '999+')
        painter.restore()


class GlyphPreview(QWidget):
    """ไอคอนขนาดใหญ่ พร้อมกรอบ em (เส้นเทา) เส้นฐาน (เส้นประส้ม) — ดูว่าวางระดับเดียวกับตัวอักษรหรือไม่"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self.project: Project | None = None
        self.icon: Icon | None = None
        self.message = 'เลือกไอคอน'

    def show_icon(self, project: Project | None, icon: Icon | None, message: str = 'เลือกไอคอน') -> None:
        self.project, self.icon, self.message = project, icon, message
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        p.fillRect(self.rect(), pal.color(QPalette.ColorRole.Base))
        if self.icon is None or self.project is None:
            p.setPen(pal.color(QPalette.ColorRole.PlaceholderText))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.message)
            return
        box = em_box(self.project, self.icon)
        area = QRectF(self.rect()).adjusted(18, 18, -18, -18)
        s = min(area.width() / box.width(), area.height() / box.height())
        p.translate(area.center().x() - box.center().x() * s, area.center().y() - box.center().y() * s)
        p.scale(s, s)
        frame = QPen(pal.color(QPalette.ColorRole.Mid), 0)
        p.setPen(frame)
        p.drawRect(box)
        guide = QPen(GUIDE, 0, Qt.PenStyle.DashLine)
        p.setPen(guide)
        y = baseline_y(self.project, self.icon)
        p.drawLine(QPointF(box.left(), y), QPointF(box.right(), y))
        p.fillPath(icon_path(self.icon), pal.color(QPalette.ColorRole.Text))


class DetailsPanel(QWidget):
    """รายละเอียดไอคอนที่เลือก — แก้ชื่อคลาสและแท็กได้ codepoint แก้ไม่ได้ (เปลี่ยนแล้วหน้าเว็บที่อ้างอยู่พัง)"""
    names_edited = Signal(int, list)
    tags_edited = Signal(int, list)
    hit_activated = Signal(object)          # scanner.Hit
    edit_requested = Signal(int)            # codepoint ที่จะเปิดตัวแก้รูป

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project: Project | None = None
        self.icon: Icon | None = None

        self.preview = GlyphPreview()
        self.samples = QHBoxLayout()
        self.sample_labels = []
        for size in SAMPLE_SIZES:
            label = QLabel()
            label.setFixedSize(size + 8, 56)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            label.setToolTip(f'{size}px')
            self.samples.addWidget(label)
            self.sample_labels.append(label)
        self.samples.addStretch()
        self.edit_button = QPushButton('แก้รูป…')
        self.edit_button.setToolTip('เปิดตัวแก้รูป (Ctrl+E หรือดับเบิลคลิกไอคอน)')
        self.edit_button.clicked.connect(lambda: self.icon and self.edit_requested.emit(self.icon.code))
        self.samples.addWidget(self.edit_button)

        self.names = QLineEdit()
        self.names.setPlaceholderText('ชื่อหลัก, ชื่อเรียกแทน')
        self.names.setToolTip('ชื่อแรกเป็นชื่อหลัก ชื่อถัดไปเป็นชื่อเรียกแทน (คั่นด้วย ,)\n'
                              'ทุกชื่อเป็นคลาส CSS ที่ใช้แสดงรูปเดียวกัน')
        self.names.editingFinished.connect(self._names_done)
        self.tags = QLineEdit()
        self.tags.setPlaceholderText('คำค้น คั่นด้วย ,')
        self.tags.editingFinished.connect(self._tags_done)
        self.code = QLabel()
        self.code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.code.setToolTip('codepoint ของไอคอนเดิมแก้ไม่ได้ — หน้าเว็บและ CSS ที่อ้างค่านี้จะพัง')
        copy_class = QToolButton(text='คัดลอกคลาส')
        copy_class.clicked.connect(lambda: self._copy(f'{self.project.prefix}{self.icon.name}'))
        copy_code = QToolButton(text='คัดลอก codepoint')
        copy_code.clicked.connect(lambda: self._copy(f'\\{self.icon.code:x}'))
        code_row = QHBoxLayout()
        code_row.addWidget(self.code)
        code_row.addStretch()
        code_row.addWidget(copy_class)
        code_row.addWidget(copy_code)
        self.size_info = QLabel()
        self.source = QLabel()
        self.source.setWordWrap(True)
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        form = QFormLayout()
        form.addRow('ชื่อคลาส', self.names)
        form.addRow('แท็ก', self.tags)
        form.addRow('codepoint', code_row)
        form.addRow('ขนาด', self.size_info)
        form.addRow('ที่มา', self.source)

        self.usage_title = QLabel()
        self.usage_title.setWordWrap(True)
        self.hits = QListWidget()
        self.hits.setToolTip('ดับเบิลคลิกเพื่อเปิดไฟล์')
        self.hits.itemActivated.connect(lambda item: self.hit_activated.emit(item.data(Qt.ItemDataRole.UserRole)))

        self.fields = [self.names, self.tags, copy_class, copy_code, self.edit_button]
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.addWidget(self.preview, 3)
        layout.addLayout(self.samples)
        layout.addLayout(form)
        layout.addWidget(self.usage_title)
        layout.addWidget(self.hits, 2)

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
        self.hits.clear()
        if self.icon is None:
            message = f'เลือก {len(icons)} ไอคอน' if icons else 'เลือกไอคอน'
            self.preview.show_icon(None, None, message)
            for label in self.sample_labels:
                label.clear()
            for w in (self.names, self.tags):
                w.clear()
            for w in (self.code, self.size_info, self.source, self.usage_title):
                w.clear()
            return
        icon = self.icon
        self.preview.show_icon(project, icon)
        dpr = self.devicePixelRatioF()
        for size, label in zip(SAMPLE_SIZES, self.sample_labels):
            label.setPixmap(render(project, icon, size, dpr=dpr))
        self.names.setText(', '.join(icon.names))
        self.names.setModified(False)
        self.tags.setText(', '.join(icon.tags))
        self.tags.setModified(False)
        self.code.setText(f'<code>\\{icon.code:x}</code> (U+{icon.code:04X})')
        self.size_info.setText(f'กว้าง {icon.width:g} · grid {icon.grid or "-"}')
        self.source.setText(icon.raw.get('vectorFont', {}).get('source', '') or '-')
        self._show_usage(icon, usage)

    def _show_usage(self, icon: Icon, usage: Usage | None) -> None:
        if usage is None:
            self.usage_title.setText('การใช้งาน: ยังไม่ได้สแกน (F5)')
            return
        count = usage.count(icon.names, icon.code)
        text = f'การใช้งาน: {count} ที่' if count else '<b style="color:#e6b84d">ไม่พบที่ใช้</b>'
        dynamic = usage.maybe_dynamic(icon.names)
        if dynamic:
            text += ('<br><span style="color:#e6b84d">อาจถูกใช้แบบประกอบชื่อในโค้ด: '
                     + ', '.join(f'{usage.prefix}{d}…' for d in dynamic) + '</span>')
        if not count:
            text += '<br><small>ชื่อที่ประกอบในโค้ด และชื่อที่เก็บในฐานข้อมูล สแกนไม่เจอ</small>'
        self.usage_title.setText(text)
        for hit in usage.hits_for(icon.names, icon.code):
            item = QListWidgetItem(f'{usage.relative(hit.path)}:{hit.line}')
            item.setData(Qt.ItemDataRole.UserRole, hit)
            self.hits.addItem(item)
        if count > self.hits.count():
            self.hits.addItem(f'… และอีก {count - self.hits.count()} ที่')


def split_list(text: str) -> list[str]:
    return [t.strip() for t in text.split(',') if t.strip()]


def thumb_grid(thumb: int) -> QSize:
    return QSize(thumb + 64, thumb + 52)
