"""หน้าต่าง "ส่งออกเป็นภาพ" — ไอคอนที่เลือกหรือทั้งชุด เป็น SVG / PNG หลายขนาด / ICO หลายขนาดในไฟล์เดียว

จำค่าที่ใช้ล่าสุดไว้ใน QSettings ของโปรแกรม · เขียนไฟล์ในเธรดแยก (ทั้งชุดหลายขนาดใช้เวลาหลายวินาที)
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPixmap
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel,
                               QProgressBar, QPushButton, QSpinBox, QToolButton, QVBoxLayout, QWidget)

from . import export, msg, theme
from .dialogs import PathField
from .project import Icon, Project
from .theme import styled

PREVIEW = 160


def _swatch(color: str) -> QPixmap:
    pm = QPixmap(16, 16)
    pm.fill(QColor(color))
    return pm


class ExportDialog(QDialog):
    """ผล: written = รายการไฟล์ที่เขียน, folder = โฟลเดอร์ปลายทาง"""

    def __init__(self, parent, project: Project, selected: list[Icon], qs: QSettings | None = None):
        super().__init__(parent)
        self.setWindowTitle('ส่งออกเป็นภาพ')
        self.resize(860, 600)
        self.project, self.selected = project, selected
        self.qs = qs or QSettings('vector-font', 'gui')
        self.written: list[Path] = []
        self.folder = Path()
        self.job = None
        self.color = str(self.qs.value('export/color', '#000000'))
        self.background = str(self.qs.value('export/background', '#ffffff'))

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)
        root.addWidget(styled(QLabel('ส่งออกเป็นภาพ'), role='h2'))
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(self._form(), 1)
        body.addWidget(self._preview_card())
        root.addLayout(body, 1)
        self.progress = QProgressBar()
        self.progress.hide()
        root.addWidget(self.progress)
        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = styled(QPushButton('ยกเลิก'), quiet=True)
        cancel.clicked.connect(self.reject)
        self.go = styled(QPushButton('ส่งออก'), primary=True)
        theme.bind(self.go, 'image-down', 'on_accent')
        self.go.clicked.connect(self.start)
        buttons.addWidget(cancel)
        buttons.addWidget(self.go)
        root.addLayout(buttons)
        self.refresh()

    # ------------------------------------------------------------ ฟอร์ม

    def _chips(self, sizes, chosen: list[int]) -> tuple[QWidget, dict[int, QToolButton]]:
        box = QWidget()
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        chips = {}
        for size in sizes:
            chip = styled(QToolButton(), chip=True)
            chip.setText(str(size))
            chip.setCheckable(True)
            chip.setChecked(size in chosen)
            chip.toggled.connect(lambda _on: self.refresh())
            row.addWidget(chip)
            chips[size] = chip
        row.addStretch()
        return box, chips

    def _sizes(self, key: str, default: list[int]) -> list[int]:
        raw = self.qs.value(key)
        try:
            return [int(v) for v in str(raw).split(',') if v] if raw is not None else default
        except ValueError:
            return default

    def _form(self) -> QFrame:
        card = styled(QFrame(), card=True)
        form = QVBoxLayout(card)
        form.setContentsMargins(16, 14, 16, 14)
        form.setSpacing(8)

        form.addWidget(styled(QLabel('ไอคอน'), role='h3'))
        self.scope = QComboBox()
        if self.selected:
            self.scope.addItem(f'ที่เลือก ({len(self.selected)} ไอคอน)', 'selected')
        self.scope.addItem(f'ทั้งชุด ({len(self.project.icons)} ไอคอน)', 'all')
        self.scope.currentIndexChanged.connect(lambda _i: self.refresh())
        form.addWidget(self.scope)

        form.addWidget(styled(QLabel('ชนิดไฟล์'), role='h3'))
        formats = set(str(self.qs.value('export/formats', 'svg,png')).split(','))
        self.svg = QCheckBox('SVG — เส้น ขยายเท่าไรก็ไม่แตก')
        self.svg.setChecked('svg' in formats)
        self.png = QCheckBox('PNG — ภาพตามขนาดที่เลือก (ขนาดเดียว = ไม่ต่อท้ายชื่อด้วยขนาด)')
        self.png.setChecked('png' in formats)
        self.ico = QCheckBox('ICO — ไอคอนโปรแกรม/เว็บ หลายขนาดในไฟล์เดียว')
        self.ico.setChecked('ico' in formats)
        png_box, self.png_chips = self._chips(export.PNG_SIZES, self._sizes('export/png_sizes', [64]))
        ico_box, self.ico_chips = self._chips(export.ICO_SIZES, self._sizes('export/ico_sizes', [16, 32, 48, 256]))
        for check, box in ((self.svg, None), (self.png, png_box), (self.ico, ico_box)):
            form.addWidget(check)
            if box is not None:
                box.setContentsMargins(26, 0, 0, 4)
                form.addWidget(box)
                check.toggled.connect(box.setEnabled)
                box.setEnabled(check.isChecked())
            check.toggled.connect(lambda _on: self.refresh())

        form.addWidget(styled(QLabel('สีและกรอบ'), role='h3'))
        colors = QHBoxLayout()
        self.color_btn = QPushButton('สีรูป')
        self.color_btn.clicked.connect(self.pick_color)
        colors.addWidget(self.color_btn)
        self.transparent = QCheckBox('พื้นโปร่งใส')
        self.transparent.setChecked(self.qs.value('export/transparent', 'true') in (True, 'true'))
        self.transparent.toggled.connect(lambda _on: self.refresh())
        colors.addWidget(self.transparent)
        self.bg_btn = QPushButton('สีพื้น')
        self.bg_btn.clicked.connect(self.pick_background)
        colors.addWidget(self.bg_btn)
        colors.addStretch()
        form.addLayout(colors)
        frame_row = QHBoxLayout()
        self.crop = QComboBox()
        self.crop.addItem('กรอบไอคอน (ทุกตัวเท่ากัน แบบ IcoMoon)', False)
        self.crop.addItem('ตัดพอดีรูป', True)
        self.crop.setCurrentIndex(1 if self.qs.value('export/crop', 'false') in (True, 'true') else 0)
        self.crop.currentIndexChanged.connect(lambda _i: self.refresh())
        frame_row.addWidget(self.crop, 1)
        frame_row.addWidget(styled(QLabel('เว้นขอบ'), role='muted'))
        self.padding = QSpinBox()
        self.padding.setRange(0, 25)
        self.padding.setSuffix(' %')
        self.padding.setValue(int(self.qs.value('export/padding', 0)))
        self.padding.valueChanged.connect(lambda _v: self.refresh())
        frame_row.addWidget(self.padding)
        form.addLayout(frame_row)

        form.addWidget(styled(QLabel('ชื่อไฟล์และที่เก็บ'), role='h3'))
        self.names = QComboBox()
        for key, text in export.NAME_STYLES.items():
            self.names.addItem(text, key)
        self.names.setCurrentIndex(max(0, self.names.findData(self.qs.value('export/names', 'class'))))
        self.names.currentIndexChanged.connect(lambda _i: self.refresh())
        form.addWidget(self.names)
        default_dir = Path.home() / 'Pictures' / self.project.family
        self.dest = PathField(str(self.qs.value('export/folder', default_dir)), folder=True)
        form.addWidget(self.dest)
        form.addStretch()
        return card

    def _preview_card(self) -> QFrame:
        card = styled(QFrame(), card=True)
        card.setFixedWidth(280)
        col = QVBoxLayout(card)
        col.setContentsMargins(16, 14, 16, 14)
        col.addWidget(styled(QLabel('ตัวอย่าง'), role='h3'))
        self.preview = QLabel()
        self.preview.setFixedSize(PREVIEW + 24, PREVIEW + 24)
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        col.addWidget(self.preview, 0, Qt.AlignmentFlag.AlignHCenter)
        self.files = styled(QLabel(), role='caption')
        self.files.setWordWrap(True)
        self.files.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.files)
        col.addStretch()
        return card

    # ------------------------------------------------------------ ค่า

    def icons(self) -> list[Icon]:
        return self.selected if self.scope.currentData() == 'selected' else list(self.project.icons)

    def options(self) -> export.ExportOptions:
        return export.ExportOptions(
            svg=self.svg.isChecked(),
            png_sizes=[s for s, c in self.png_chips.items() if c.isChecked()] if self.png.isChecked() else [],
            ico_sizes=[s for s, c in self.ico_chips.items() if c.isChecked()] if self.ico.isChecked() else [],
            color=self.color, background=None if self.transparent.isChecked() else self.background,
            padding=self.padding.value() / 100, crop=bool(self.crop.currentData()), names=self.names.currentData())

    def pick_color(self):
        c = QColorDialog.getColor(QColor(self.color), self, 'สีรูป')
        if c.isValid():
            self.color = c.name()
            self.refresh()

    def pick_background(self):
        c = QColorDialog.getColor(QColor(self.background), self, 'สีพื้น')
        if c.isValid():
            self.background = c.name()
            self.transparent.setChecked(False)
            self.refresh()

    def refresh(self):
        self.color_btn.setIcon(_swatch(self.color))
        self.bg_btn.setIcon(_swatch(self.background))
        self.bg_btn.setEnabled(not self.transparent.isChecked())
        opts, icons = self.options(), self.icons()
        files = export.planned(self.project, icons, Path(self.dest.text() or '.'), opts) if icons else []
        if not files:
            self.files.setText('เลือกชนิดไฟล์และขนาดอย่างน้อยหนึ่งอย่าง')
        else:
            first = [p.name for p, icon, _k, _s in files if icon is icons[0]]
            more = len(files) - len(first)
            self.files.setText('ไฟล์ของไอคอนแรก: ' + ', '.join(first)
                               + (f'\nรวม {len(files)} ไฟล์' if more else ''))
        self.go.setEnabled(bool(files))
        # ตัวอย่าง: ไอคอนแรก ขนาด 160 บนลายตารางสีอ่อนเสมอ (เห็นส่วนโปร่งใส และรูปสีเข้มไม่จมในธีมมืด)
        pm = QPixmap(PREVIEW + 24, PREVIEW + 24)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        t = theme.tokens()
        for y in range(0, PREVIEW + 24, 12):
            for x in range(0, PREVIEW + 24, 12):
                p.fillRect(x, y, 12, 12, QColor('#e5e7eb' if (x + y) // 12 % 2 else '#ffffff'))
        if icons:
            p.drawImage(12, 12, export.render(self.project, icons[0], PREVIEW, opts))
        p.setPen(QColor(t.border))
        p.drawRect(12, 12, PREVIEW - 1, PREVIEW - 1)
        p.end()
        self.preview.setPixmap(pm)

    # ------------------------------------------------------------ เขียนไฟล์

    def start(self):
        from .ai_dialogs import Job
        opts, icons = self.options(), self.icons()
        folder = Path(self.dest.text()).expanduser()
        if not self.dest.text():
            msg.warn(self, 'ยังไม่ได้เลือกโฟลเดอร์', 'เลือกโฟลเดอร์ที่จะเก็บไฟล์')
            return
        files = export.planned(self.project, icons, folder, opts)
        existing = [p for p, *_ in files if p.exists()]
        if existing and not msg.confirm(self, 'เขียนทับไฟล์เดิม',
                                        f'มีไฟล์เดิม {len(existing)} ไฟล์ เช่น {existing[0].name}\nเขียนทับหรือไม่?',
                                        yes='เขียนทับ'):
            return
        self._remember(opts, folder)
        self.folder = folder
        self.go.setEnabled(False)
        self.progress.setRange(0, len(files))
        self.progress.setValue(0)
        self.progress.show()
        self.job = Job(lambda progress: export.export_icons(self.project, icons, folder, opts, progress), self)
        self.job.progress.connect(lambda n, _total: self.progress.setValue(n))
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.start()

    def _done(self, written: list[Path]):
        self.written = written
        self.accept()

    def _failed(self, text: str):
        self.progress.hide()
        self.go.setEnabled(True)
        msg.error(self, 'ส่งออกไม่ได้', text)

    def _remember(self, opts: export.ExportOptions, folder: Path):
        q = self.qs
        q.setValue('export/formats', ','.join(f for f, on in (('svg', self.svg.isChecked()),
                                                               ('png', self.png.isChecked()),
                                                               ('ico', self.ico.isChecked())) if on))
        q.setValue('export/png_sizes', ','.join(str(s) for s, c in self.png_chips.items() if c.isChecked()))
        q.setValue('export/ico_sizes', ','.join(str(s) for s, c in self.ico_chips.items() if c.isChecked()))
        q.setValue('export/color', self.color)
        q.setValue('export/background', self.background)
        q.setValue('export/transparent', 'true' if self.transparent.isChecked() else 'false')
        q.setValue('export/crop', 'true' if opts.crop else 'false')
        q.setValue('export/padding', self.padding.value())
        q.setValue('export/names', opts.names)
        q.setValue('export/folder', str(folder))

    def sizeHint(self) -> QSize:
        return QSize(860, 600)
