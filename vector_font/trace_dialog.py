"""หน้าต่าง "แปลงภาพเป็นไอคอน" — เลือกไฟล์ภาพหรือวางจากคลิปบอร์ด ปรับค่าแล้วเห็นผลทันที

ไม่ใช้ AI: ภาพ → ขาวดำ → ตัดขอบ → vtracer → รูปทึบสีเดียว (ดู trace.py)
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QImage, QPixmap
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QSlider, QVBoxLayout)

from . import theme, trace
from .project import CLASS_NAME, Icon, Project, slug
from .theme import styled
from .widgets import GlyphPreview, SAMPLE_SIZES, render

IMAGE_FILTER = 'ภาพ (*.png *.jpg *.jpeg *.webp *.bmp *.gif);;ทุกไฟล์ (*)'


class TraceDialog(QDialog):
    def __init__(self, parent, project: Project, data: bytes | None = None, name: str = '', source: str = ''):
        super().__init__(parent)
        self.setWindowTitle('แปลงภาพเป็นไอคอน')
        self.resize(980, 640)
        self.project = project
        self.data, self.source = data, source
        self.icon = None            # IconData ล่าสุดที่แปลงได้
        self.edit_after = False
        self.timer = QTimer(self, singleShot=True, interval=150)
        self.timer.timeout.connect(self.retrace)

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 14)
        root.setSpacing(12)
        root.addWidget(styled(QLabel('แปลงภาพเป็นไอคอน'), role='h2'))
        hint = styled(QLabel('ภาพสีเข้มบนพื้นสว่างให้ผลดีที่สุด (โลโก้ ภาพไอคอน ภาพจาก AI) — '
                             'ภาพถ่ายหรือภาพหลายสีจะได้แค่เงาขาวดำ'), role='muted')
        hint.setWordWrap(True)
        root.addWidget(hint)

        body = QHBoxLayout()
        body.setSpacing(12)
        left = styled(QFrame(), card=True)
        left_layout = QVBoxLayout(left)
        left_layout.setContentsMargins(14, 14, 14, 14)
        left_layout.addWidget(styled(QLabel('ภาพต้นทาง'), role='h3'))
        self.original = QLabel('ยังไม่มีภาพ')
        self.original.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.original.setMinimumSize(280, 280)
        styled(self.original, role='muted')
        left_layout.addWidget(self.original, 1)
        pick_row = QHBoxLayout()
        pick = QPushButton('เลือกไฟล์…')
        theme.bind(pick, 'folder-open')
        pick.clicked.connect(self.pick_file)
        paste = QPushButton('วางจากคลิปบอร์ด')
        theme.bind(paste, 'clipboard-paste')
        paste.clicked.connect(self.paste)
        pick_row.addWidget(pick)
        pick_row.addWidget(paste)
        left_layout.addLayout(pick_row)
        body.addWidget(left, 1)

        right = styled(QFrame(), card=True)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(14, 14, 14, 14)
        right_layout.addWidget(styled(QLabel('ไอคอนที่ได้'), role='h3'))
        self.preview = GlyphPreview()
        right_layout.addWidget(self.preview, 1)
        samples = QHBoxLayout()
        self.samples = []
        for size in SAMPLE_SIZES:
            label = QLabel()
            label.setFixedSize(size + 10, 54)
            label.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)
            samples.addWidget(label)
            self.samples.append(label)
        samples.addStretch()
        right_layout.addLayout(samples)
        self.status = styled(QLabel(), role='caption')
        self.status.setWordWrap(True)
        right_layout.addWidget(self.status)
        body.addWidget(right, 1)

        controls = styled(QFrame(), card=True)
        controls.setFixedWidth(250)
        form = QVBoxLayout(controls)
        form.setContentsMargins(14, 14, 14, 14)
        form.setSpacing(8)
        form.addWidget(styled(QLabel('เกณฑ์ขาวดำ'), role='h3'))
        self.auto_threshold = QCheckBox('อัตโนมัติ')
        self.auto_threshold.setChecked(True)
        self.threshold = QSlider(Qt.Orientation.Horizontal)
        self.threshold.setRange(1, 254)
        self.threshold.setValue(128)
        self.threshold.setEnabled(False)
        self.auto_threshold.toggled.connect(lambda on: (self.threshold.setEnabled(not on), self.timer.start()))
        self.threshold.valueChanged.connect(lambda _v: self.timer.start())
        form.addWidget(self.auto_threshold)
        form.addWidget(self.threshold)
        form.addWidget(styled(QLabel('กลับสี'), role='h3'))
        self.invert = QComboBox()
        self.invert.addItems(['อัตโนมัติ (พื้นเข้ม = กลับ)', 'ไม่กลับ', 'กลับสี'])
        self.invert.currentIndexChanged.connect(lambda _i: self.timer.start())
        form.addWidget(self.invert)
        form.addWidget(styled(QLabel('รายละเอียด'), role='h3'))
        self.detail = QComboBox()
        for key, text in (('smooth', 'เรียบ (เส้นน้อย)'), ('normal', 'ปกติ'), ('fine', 'ละเอียด')):
            self.detail.addItem(text, key)
        self.detail.setCurrentIndex(1)
        self.detail.currentIndexChanged.connect(lambda _i: self.timer.start())
        form.addWidget(self.detail)
        self.fit = QCheckBox('ตัดขอบให้เต็มกรอบไอคอน')
        self.fit.setChecked(True)
        self.fit.toggled.connect(lambda _on: self.timer.start())
        form.addWidget(self.fit)
        form.addSpacing(8)
        form.addWidget(styled(QLabel('ชื่อคลาส'), role='h3'))
        self.name = QLineEdit(name)
        self.name.setPlaceholderText('เช่น company-logo')
        form.addWidget(self.name)
        form.addStretch()
        body.addWidget(controls)
        root.addLayout(body, 1)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel = styled(QPushButton('ยกเลิก'), quiet=True)
        cancel.clicked.connect(self.reject)
        self.add_btn = QPushButton('เพิ่มเป็นไอคอนใหม่')
        self.add_btn.clicked.connect(lambda: self.finish(False))
        self.edit_btn = styled(QPushButton('เพิ่มแล้วแก้รูป'), primary=True)
        theme.bind(self.edit_btn, 'pen-tool', 'on_accent')
        self.edit_btn.clicked.connect(lambda: self.finish(True))
        for b in (cancel, self.add_btn, self.edit_btn):
            buttons.addWidget(b)
        root.addLayout(buttons)
        self._sync_buttons()
        if data:
            self.set_image(data, name, source)

    # ------------------------------------------------------------ ภาพต้นทาง

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, 'เลือกภาพ', str(Path.home()), IMAGE_FILTER)
        if path:
            p = Path(path)
            try:
                self.set_image(p.read_bytes(), slug(p.stem), str(p))
            except OSError as e:
                self.status.setText(f'อ่านไฟล์ไม่ได้: {e}')

    def paste(self):
        image = QGuiApplication.clipboard().image()
        if image.isNull():
            self.status.setText('คลิปบอร์ดไม่มีภาพ')
            return
        buf = QBuffer()
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buf, 'PNG')
        self.set_image(bytes(buf.data()), self.name.text() or 'pasted-image', 'ภาพจากคลิปบอร์ด')

    def set_image(self, data: bytes, name: str = '', source: str = ''):
        self.data, self.source = data, source
        if name and not self.name.text():
            self.name.setText(name)
        image = QImage.fromData(data)
        if image.isNull():
            self.original.setText('แสดงตัวอย่างภาพนี้ไม่ได้')
        else:
            pm = QPixmap.fromImage(image).scaled(QSize(300, 300), Qt.AspectRatioMode.KeepAspectRatio,
                                                Qt.TransformationMode.SmoothTransformation)
            self.original.setPixmap(pm)
        self.retrace()

    # ------------------------------------------------------------ แปลง

    def options(self) -> trace.TraceOptions:
        invert = {0: None, 1: False, 2: True}[self.invert.currentIndex()]
        return trace.TraceOptions(threshold=None if self.auto_threshold.isChecked() else self.threshold.value(),
                                  invert=invert, detail=self.detail.currentData(), fit=self.fit.isChecked())

    def retrace(self):
        if not self.data:
            return
        try:
            self.icon = trace.image_to_icon(self.data, self.name.text().strip() or 'image', self.project.height,
                                            self.source, self.options())
        except (ValueError, ImportError) as e:
            self.icon = None
            self.preview.show_icon(None, None, 'แปลงไม่ได้')
            for label in self.samples:
                label.clear()
            self.status.setText(str(e))
            self._sync_buttons()
            return
        raw = {'icon': {'paths': self.icon.paths, 'width': self.icon.width, 'grid': 0},
               'properties': {'name': self.icon.name, 'code': 0}}
        shown = Icon(raw, self.project.height)
        self.preview.show_icon(self.project, shown)
        dpr = self.devicePixelRatioF()
        for size, label in zip(SAMPLE_SIZES, self.samples):
            label.setPixmap(render(self.project, shown, size, dpr=dpr))
        nodes = sum(d.count('C') + d.count('L') for d in self.icon.paths)
        warnings = [w for w in self.icon.warnings if not w.startswith('แปลงจากภาพ')]
        self.status.setText(f'{nodes} ช่วงเส้น' + (' · ' + ' · '.join(warnings) if warnings else '')
                            + (' · เส้นเยอะ ลองรายละเอียด "เรียบ"' if nodes > 400 else ''))
        self._sync_buttons()

    def _sync_buttons(self):
        for b in (self.add_btn, self.edit_btn):
            b.setEnabled(self.icon is not None)

    def finish(self, edit: bool):
        name = self.name.text().strip()
        if self.icon is None:
            return
        if not CLASS_NAME.match(name or '-'):
            self.status.setText('ชื่อคลาสใช้ได้แค่ A-Z a-z 0-9 _ -')
            return
        self.icon.name = name
        self.icon.tags = [name]
        self.edit_after = edit
        self.accept()
