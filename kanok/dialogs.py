"""กล่องโต้ตอบ: รายงานผล, ตัวเลือกการนำเข้า, สร้างชุดใหม่, ตั้งค่าชุดไอคอน"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel,
                               QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget)

from . import theme
from .project import Project
from .settings import ProjectSettings
from .theme import styled


def action_buttons(dialog: QDialog, ok: str = 'ตกลง', cancel: str = 'ยกเลิก') -> QDialogButtonBox:
    """ปุ่มภาษาไทย (Qt ไม่มีคำแปลไทยของปุ่มมาตรฐาน) — ปุ่มยืนยันเป็นปุ่มหลัก"""
    box = QDialogButtonBox()
    styled(box.addButton(ok, QDialogButtonBox.ButtonRole.AcceptRole), primary=True).setDefault(True)
    styled(box.addButton(cancel, QDialogButtonBox.ButtonRole.RejectRole), quiet=True)
    box.accepted.connect(dialog.accept)
    box.rejected.connect(dialog.reject)
    return box


class ReportDialog(QDialog):
    """ข้อความยาว (ผล build/ตรวจ/นำเข้า) — ok=True/False ใส่หัวสีเขียว/แดง"""

    def __init__(self, parent, title: str, text: str, ok: bool | None = None, folder: Path | None = None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(760, 520)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.addWidget(styled(QLabel(title), role='h2'))
        top.addStretch()
        if ok is not None:
            head = styled(QLabel('✓ ผ่าน' if ok else '✕ ไม่ผ่าน — ห้ามนำไปใช้'), role='ok' if ok else 'bad')
            top.addWidget(head)
        layout.addLayout(top)
        body = QPlainTextEdit(text)
        body.setReadOnly(True)
        layout.addWidget(body)
        buttons = QDialogButtonBox()
        styled(buttons.addButton('ปิด', QDialogButtonBox.ButtonRole.RejectRole), primary=True)
        buttons.rejected.connect(self.reject)
        if folder is not None:
            open_btn = buttons.addButton('เปิดโฟลเดอร์', QDialogButtonBox.ButtonRole.ActionRole)
            theme.bind(open_btn, 'folder-open')
            open_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))))
        layout.addWidget(buttons)


class PathField(QWidget):
    """ช่อง path + ปุ่มเลือก"""

    def __init__(self, text: str = '', folder: bool = False, filter: str = ''):
        super().__init__()
        self.edit = QLineEdit(text)
        self.folder, self.filter = folder, filter
        btn = QPushButton('เลือก…')
        btn.clicked.connect(self._pick)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addWidget(self.edit)
        row.addWidget(btn)

    def _pick(self):
        start = self.edit.text() or str(Path.home())
        if self.folder:
            path = QFileDialog.getExistingDirectory(self, 'เลือกโฟลเดอร์', start)
        else:
            path, _ = QFileDialog.getOpenFileName(self, 'เลือกไฟล์', start, self.filter)
        if path:
            self.edit.setText(path)

    def text(self) -> str:
        return self.edit.text().strip()


class ImportOptionsDialog(QDialog):
    """ถามเมื่อนำเข้าฟอนต์หรือ selection.json — ใช้ codepoint เดิมไหม และอ่านชื่อจาก CSS ไหน"""

    def __init__(self, parent, keep_codes: bool):
        super().__init__(parent)
        self.setWindowTitle('นำเข้าจากฟอนต์ / selection.json')
        self.keep = QCheckBox('ใช้ codepoint จากต้นทาง (ถ้าไม่ชนกับไอคอนที่มีอยู่)')
        self.keep.setChecked(keep_codes)
        self.names_css = PathField(filter='CSS (*.css)')
        hint = QLabel('ฟอนต์ไอคอนส่วนใหญ่ไม่มีชื่อไอคอนอยู่ในตัว ชื่ออยู่ใน CSS ที่มากับฟอนต์ '
                      '(เช่น bootstrap.css, font-awesome.css) — ไม่เลือกจะตั้งชื่อตาม glyph หรือ codepoint')
        hint.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow(self.keep)
        form.addRow('CSS สำหรับชื่อ', self.names_css)
        form.addRow(hint)
        form.addRow(action_buttons(self))

    def values(self) -> tuple[bool, list[str]]:
        css = self.names_css.text()
        return self.keep.isChecked(), [css] if css else []


class NewProjectDialog(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle('สร้างชุดไอคอนใหม่')
        self.family = QLineEdit('my-icons')
        self.prefix = QLineEdit('icon-')
        form = QFormLayout(self)
        form.addRow('font-family', self.family)
        form.addRow('คำนำหน้าคลาส', self.prefix)
        form.addRow(action_buttons(self))

    def values(self) -> tuple[str, str]:
        return self.family.text().strip(), self.prefix.text().strip()


class SettingsDialog(QDialog):
    """ตั้งค่าชุดไอคอน: ชื่อฟอนต์/คำนำหน้า (อยู่ใน selection.json) + ค่าของโปรแกรม (build, ตรวจ, สแกน)"""

    def __init__(self, parent, project: Project, settings: ProjectSettings):
        super().__init__(parent)
        self.setWindowTitle('ตั้งค่าชุดไอคอน')
        self.resize(720, 0)
        self.family = QLineEdit(project.family)
        self.prefix = QLineEdit(project.prefix)
        self.prefix.setToolTip('เปลี่ยนแล้วคลาสทุกตัวเปลี่ยนชื่อ — หน้าเว็บที่ใช้ชื่อเดิมจะไม่มีไอคอน')
        self.output_dir = PathField(settings.output_dir, folder=True)
        self.font_url = QLineEdit(settings.font_url)
        self.ref_font = PathField(settings.ref_font, filter='ฟอนต์ (*.ttf *.otf *.woff *.woff2)')
        self.ref_css = PathField(settings.ref_css, filter='CSS (*.css)')
        self.demo_html = PathField(settings.demo_html, filter='HTML (*.html)')
        self.demo_html.edit.setPlaceholderText('index.html ข้าง CSS')
        self.demo_html.setToolTip('นำไปใช้กับโปรเจ็คแล้วเขียนหน้านี้ใหม่ทุกครั้ง (HTML ไฟล์เดียว ฝังฟอนต์ในตัว)')
        self.uses_css = QPlainTextEdit('\n'.join(settings.uses_css))
        self.uses_css.setFixedHeight(64)
        self.scan_roots = QPlainTextEdit('\n'.join(settings.scan_roots))
        self.scan_roots.setFixedHeight(64)
        self.skip_dirs = QLineEdit(', '.join(settings.skip_dirs))

        form = QFormLayout(self)
        form.addRow(styled(QLabel('ฟอนต์ (บันทึกใน selection.json)'), role='h3'))
        form.addRow('font-family', self.family)
        form.addRow('คำนำหน้าคลาส', self.prefix)
        form.addRow(styled(QLabel('BUILD'), role='h3'))
        form.addRow('โฟลเดอร์ผลลัพธ์', self.output_dir)
        form.addRow('path ฟอนต์ใน CSS', self.font_url)
        form.addRow(styled(QLabel('ตรวจเทียบของเดิม'), role='h3'))
        form.addRow('ฟอนต์เดิม', self.ref_font)
        form.addRow('CSS ที่กำหนดคลาส', self.ref_css)
        form.addRow('CSS ที่อ้าง codepoint\n(บรรทัดละไฟล์)', self.uses_css)
        form.addRow('หน้าตัวอย่างไอคอน', self.demo_html)
        form.addRow(styled(QLabel('สแกนการใช้งาน'), role='h3'))
        form.addRow('โฟลเดอร์ที่สแกน\n(บรรทัดละโฟลเดอร์)', self.scan_roots)
        form.addRow('ข้ามโฟลเดอร์ชื่อ', self.skip_dirs)
        form.addRow(action_buttons(self))

    def values(self) -> tuple[str, str, ProjectSettings]:
        lines = lambda w: [x.strip() for x in w.toPlainText().splitlines() if x.strip()]
        settings = ProjectSettings(
            output_dir=self.output_dir.text(),
            font_url=self.font_url.text() or 'fonts/',
            ref_font=self.ref_font.text(),
            ref_css=self.ref_css.text(),
            demo_html=self.demo_html.text(),
            uses_css=lines(self.uses_css),
            scan_roots=lines(self.scan_roots),
            skip_dirs=[x.strip() for x in self.skip_dirs.text().split(',') if x.strip()],
        )
        return self.family.text().strip(), self.prefix.text().strip(), settings
