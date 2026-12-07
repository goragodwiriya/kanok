"""หน้าจอ AI: ตั้งค่า OpenRouter, ตรวจชื่อ/คำค้นที่ AI แนะนำ, สร้างไอคอนจากข้อความ

งานที่ต้องรอเครือข่ายทำในเธรดแยก (Job) — เธรดผูกกับหน้าต่างหลัก ปิดกล่องโต้ตอบระหว่างรอได้โดยไม่ค้าง
ผลของ AI ไม่ลงชุดไอคอนจนกว่าผู้ใช้กดใช้ และใช้แล้วย้อนกลับได้
"""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QProgressBar, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from . import ai
from .project import CLASS_NAME, Icon, Project
from .widgets import render


class Job(QThread):
    """เรียก fn() ในเธรดแยก — ส่งผลกลับทาง done หรือข้อความผิดพลาดทาง failed"""
    done = Signal(object)
    failed = Signal(str)
    progress = Signal(int, int)

    def __init__(self, fn, parent):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.progress.emit))
        except ai.AiError as e:
            self.failed.emit(str(e))
        except Exception as e:      # ข้อผิดพลาดที่ไม่คาด — แจ้งผู้ใช้แทนการปิดเธรดเงียบ ๆ
            self.failed.emit(f'{type(e).__name__}: {e}')


def png_of(project: Project, icon: Icon, size: int = 128) -> bytes:
    """ภาพไอคอนสีดำบนพื้นขาว สำหรับส่งให้โมเดลดู"""
    pm = QPixmap(size, size)
    pm.fill(QColor('white'))
    p = QPainter(pm)
    p.drawPixmap(8, 8, render(project, icon, size - 16, QColor('black')))
    p.end()
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    pm.save(buf, 'PNG')
    return bytes(buf.data())


class AiSettingsDialog(QDialog):
    def __init__(self, parent, cfg: ai.AiConfig):
        super().__init__(parent)
        self.setWindowTitle('ตั้งค่า AI (OpenRouter)')
        self.resize(680, 0)
        self.cfg = cfg
        self.models: list[ai.ModelInfo] = []
        self.key = QLineEdit(cfg.api_key)
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.key.setPlaceholderText('sk-or-...')
        show = QCheckBox('แสดง')
        show.toggled.connect(lambda on: self.key.setEchoMode(
            QLineEdit.EchoMode.Normal if on else QLineEdit.EchoMode.Password))
        get_key = QPushButton('ขอ key…')
        get_key.clicked.connect(lambda: QDesktopServices.openUrl(QUrl('https://openrouter.ai/keys')))
        key_row = QHBoxLayout()
        key_row.addWidget(self.key, 1)
        key_row.addWidget(show)
        key_row.addWidget(get_key)
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.model.setEditText(cfg.model)
        self.model.setToolTip('รหัสโมเดลของ OpenRouter เช่น ผู้ผลิต/ชื่อรุ่น — กด "โหลดรายชื่อ" เพื่อเลือกจากรายการ')
        self.vision_only = QCheckBox('เฉพาะที่ดูภาพได้')
        self.vision_only.setChecked(True)
        self.vision_only.toggled.connect(self._fill_models)
        load = QPushButton('โหลดรายชื่อ')
        load.clicked.connect(self._load_models)
        model_row = QHBoxLayout()
        model_row.addWidget(self.model, 1)
        model_row.addWidget(self.vision_only)
        model_row.addWidget(load)
        self.status = QLabel(f'key เก็บที่ {ai.CONFIG_FILE} (อ่านได้เฉพาะผู้ใช้นี้) — ไม่ได้ใช้ key ของเว็บ')
        self.status.setWordWrap(True)
        note = QLabel('<small>แนะนำคำค้นต้องใช้โมเดลที่ดูภาพได้ · สร้างไอคอนใช้โมเดลใดก็ได้ที่เขียน SVG ได้ดี '
                      '· ค่าใช้จ่ายคิดตามการใช้งานจริงของบัญชี OpenRouter</small>')
        note.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow('API key', key_row)
        form.addRow('โมเดล', model_row)
        form.addRow(self.status)
        form.addRow(note)
        buttons = QDialogButtonBox()
        buttons.addButton('บันทึก', QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton('ยกเลิก', QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def _load_models(self):
        self.status.setText('กำลังโหลดรายชื่อโมเดล…')
        job = Job(lambda _p: ai.list_models(), self.parent() or self)
        job.done.connect(self._models_loaded)
        job.failed.connect(self.status.setText)
        job.start()

    def _models_loaded(self, models: list[ai.ModelInfo]):
        self.models = models
        self.status.setText(f'โมเดล {len(models)} รายการ ({sum(m.vision for m in models)} ดูภาพได้)')
        if not self.model.currentText().strip():
            best = ai.pick_default(models)
            if best:
                self.model.setEditText(best.id)
        self._fill_models()

    def _fill_models(self):
        current = self.model.currentText()
        self.model.clear()
        for m in self.models:
            if m.vision or not self.vision_only.isChecked():
                self.model.addItem(m.label(), m.id)
        index = self.model.findData(current)
        if index >= 0:
            self.model.setCurrentIndex(index)
        self.model.setEditText(current)

    def model_id(self) -> str:
        index = self.model.findText(self.model.currentText())
        value = self.model.itemData(index) if index >= 0 else self.model.currentText()
        return str(value or '').strip()

    def values(self) -> ai.AiConfig:
        model = self.model_id()
        info = next((m for m in self.models if m.id == model), None)
        vision = info.vision if info else (model == self.cfg.model and self.cfg.vision)
        return ai.AiConfig(api_key=self.key.text().strip(), model=model, vision=vision)


class SuggestDialog(QDialog):
    """AI แนะนำชื่อ/คำค้น แล้วให้ตรวจก่อนใช้

    คำค้น = เพิ่มเข้าแท็ก (ติ๊กไว้) · ชื่อ = เพิ่มเป็นชื่อเรียกแทน (ไม่ติ๊กไว้ — ไม่เปลี่ยนชื่อเดิมที่หน้าเว็บใช้อยู่)
    """

    def __init__(self, parent, project: Project, icons: list[Icon], client, job_parent):
        super().__init__(parent)
        self.setWindowTitle(f'AI แนะนำชื่อและคำค้น — {len(icons)} ไอคอน')
        self.resize(980, 620)
        self.project, self.icons, self.client = project, icons, client
        self.results: dict[str, ai.Suggestion] = {}
        self.cost = 0.0
        self.table = QTableWidget(len(icons), 5)
        self.table.setHorizontalHeaderLabels(['', 'ชื่อปัจจุบัน', 'ใช้คำค้น', 'คำค้นที่แนะนำ (แก้ได้)',
                                              'เพิ่มชื่อเรียกแทน'])
        self.table.verticalHeader().setVisible(False)
        self.table.setIconSize(QSize(32, 32))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.rows = []
        for r, icon in enumerate(icons):
            thumb = QTableWidgetItem()
            thumb.setIcon(QIcon(render(project, icon, 32)))
            self.table.setItem(r, 0, thumb)
            self.table.setItem(r, 1, QTableWidgetItem(', '.join(icon.names)))
            use_tags, tags, use_name = QCheckBox(), QLineEdit(), QCheckBox()
            use_tags.setChecked(True)
            use_name.setToolTip('ติ๊กเพื่อเพิ่มเป็นชื่อเรียกแทน — ชื่อเดิมยังอยู่ หน้าเว็บที่ใช้ชื่อเดิมไม่กระทบ')
            for box in (use_tags, use_name):     # กรอบช่องติ๊กให้เห็นบนพื้นตารางของธีมมืด
                pal = box.palette()
                pal.setColor(QPalette.ColorRole.Base, QColor('#3a3e46'))
                box.setPalette(pal)
            tags.setPlaceholderText('รอผล…')
            for w in (use_tags, tags, use_name):
                w.setEnabled(False)
            self.table.setCellWidget(r, 2, use_tags)
            self.table.setCellWidget(r, 3, tags)
            self.table.setCellWidget(r, 4, use_name)
            self.rows.append((icon, use_tags, tags, use_name))
        self.table.resizeColumnToContents(0)
        self.table.setColumnWidth(1, 200)
        self.table.setColumnWidth(4, 200)
        self.progress = QProgressBar()
        self.progress.setRange(0, len(icons))
        self.status = QLabel('กำลังถาม AI…')
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        row = QHBoxLayout()
        row.addWidget(self.status, 1)
        row.addWidget(self.progress)
        layout.addLayout(row)
        self.buttons = QDialogButtonBox()
        self.apply_btn = self.buttons.addButton('ใช้ที่ติ๊กไว้', QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton('ปิด', QDialogButtonBox.ButtonRole.RejectRole)
        self.apply_btn.setEnabled(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        items = [(str(icon.code), png_of(project, icon), icon.names) for icon in icons]
        self.job = Job(lambda progress: ai.suggest(client, items, progress), job_parent)
        self.job.progress.connect(lambda n, total: self.progress.setValue(n))
        self.job.done.connect(self._done)
        self.job.failed.connect(lambda msg: self.status.setText(f'ไม่สำเร็จ: {msg}'))
        self.job.start()

    def _done(self, result):
        self.results, self.cost = result
        found = 0
        for icon, use_tags, tags, use_name in self.rows:
            s = self.results.get(str(icon.code))
            if s is None:
                tags.setPlaceholderText('AI ไม่ได้ตอบไอคอนนี้')
                continue
            found += 1
            new_tags = [t for t in s.tags if t.lower() not in (x.lower() for x in icon.tags)]
            tags.setText(', '.join(new_tags))
            for w in (use_tags, tags):
                w.setEnabled(True)
            if s.name and s.name not in icon.names and CLASS_NAME.match(s.name):
                use_name.setText(s.name)
                use_name.setEnabled(True)
        self.progress.setValue(len(self.rows))
        self.status.setText(f'ได้คำแนะนำ {found} / {len(self.rows)} ไอคอน · ค่าใช้จ่ายประมาณ ${self.cost:.4f}')
        self.apply_btn.setEnabled(found > 0)

    def chosen(self) -> list[tuple[int, list[str], str | None]]:
        """[(codepoint, คำค้นที่จะเพิ่ม, ชื่อเรียกแทนที่จะเพิ่ม)]"""
        out = []
        for icon, use_tags, tags, use_name in self.rows:
            new_tags = [t.strip() for t in tags.text().split(',') if t.strip()] if use_tags.isChecked() else []
            alias = use_name.text() if use_name.isChecked() and use_name.isEnabled() else None
            if new_tags or alias:
                out.append((icon.code, new_tags, alias))
        return out


class GenerateDialog(QDialog):
    """สร้างไอคอนจากข้อความ — ขอหลายแบบพร้อมกัน เลือกหนึ่งแบบไปเพิ่มเป็นไอคอนใหม่ (แก้รูปต่อได้)"""

    def __init__(self, parent, project: Project, examples: list[Icon], client, job_parent):
        super().__init__(parent)
        self.setWindowTitle('สร้างไอคอนด้วย AI')
        self.resize(900, 640)
        self.project, self.examples, self.client, self.job_parent = project, examples, client, job_parent
        self.candidates: list[ai.Candidate] = []
        self.edit_after = False
        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText('อธิบายไอคอนที่ต้องการ เช่น "ถังขยะมีฝาเปิด" หรือ "shopping cart with a plus sign"')
        self.prompt.setFixedHeight(70)
        self.count = QSpinBox()
        self.count.setRange(1, 6)
        self.count.setValue(4)
        self.generate_btn = QPushButton('สร้าง')
        self.generate_btn.setDefault(True)
        self.generate_btn.clicked.connect(self.start)
        top = QHBoxLayout()
        top.addWidget(QLabel('จำนวนแบบ'))
        top.addWidget(self.count)
        top.addStretch()
        top.addWidget(self.generate_btn)
        names = ', '.join(i.name for i in examples[:5]) or '-'
        style = QLabel(f'ตัวอย่างสไตล์ที่ส่งให้ AI: {names} (เลือกไอคอนในหน้าหลักก่อนเปิด เพื่อกำหนดเอง)')
        style.setWordWrap(True)
        self.results = QListWidget()
        self.results.setViewMode(QListWidget.ViewMode.IconMode)
        self.results.setIconSize(QSize(96, 96))
        self.results.setGridSize(QSize(150, 150))
        self.results.setResizeMode(QListWidget.ResizeMode.Adjust)
        self.results.setMovement(QListWidget.Movement.Static)
        self.results.currentRowChanged.connect(self._selected)
        self.results.itemDoubleClicked.connect(lambda _i: self._finish(edit=True))
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.name = QLineEdit()
        self.name.setPlaceholderText('ชื่อคลาสของไอคอนใหม่')
        self.add_btn = QPushButton('เพิ่มเป็นไอคอนใหม่')
        self.edit_btn = QPushButton('เพิ่มแล้วแก้รูป')
        self.add_btn.clicked.connect(lambda: self._finish(edit=False))
        self.edit_btn.clicked.connect(lambda: self._finish(edit=True))
        close = QPushButton('ปิด')
        close.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(QLabel('ชื่อ'))
        bottom.addWidget(self.name, 1)
        bottom.addWidget(self.add_btn)
        bottom.addWidget(self.edit_btn)
        bottom.addWidget(close)
        layout = QVBoxLayout(self)
        layout.addWidget(self.prompt)
        layout.addLayout(top)
        layout.addWidget(style)
        layout.addWidget(self.results, 1)
        layout.addWidget(self.status)
        layout.addLayout(bottom)
        self._selected(-1)

    def start(self):
        prompt = self.prompt.toPlainText().strip()
        if not prompt:
            self.status.setText('พิมพ์คำอธิบายก่อน')
            return
        examples = [(i.name, i.paths, i.width) for i in self.examples]
        count, height = self.count.value(), self.project.height
        self.generate_btn.setEnabled(False)
        self.status.setText(f'กำลังสร้าง {count} แบบ… (อาจใช้เวลาครึ่งนาทีถึงหลายนาที)')
        self.job = Job(lambda _p: ai.generate(self.client, prompt, examples, count, height), self.job_parent)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self.job.start()

    def _failed(self, message: str):
        self.generate_btn.setEnabled(True)
        self.status.setText(f'ไม่สำเร็จ: {message}')

    def _done(self, candidates: list[ai.Candidate]):
        self.generate_btn.setEnabled(True)
        base = len(self.candidates)
        self.candidates.extend(candidates)
        ok = 0
        for i, c in enumerate(candidates):
            if c.icon is not None:
                raw = {'icon': {'paths': c.icon.paths, 'width': c.icon.width, 'grid': 0},
                       'properties': {'name': c.icon.name, 'code': 0}}
                item = QListWidgetItem(QIcon(render(self.project, Icon(raw, self.project.height), 96)),
                                       f'แบบ {base + i + 1}')
                if c.icon.warnings:
                    item.setToolTip('\n'.join(c.icon.warnings))
                ok += 1
            else:
                item = QListWidgetItem(f'แบบ {base + i + 1} ใช้ไม่ได้\n{c.error[:60]}')
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
                item.setToolTip(c.error)
            item.setData(Qt.ItemDataRole.UserRole, base + i)
            self.results.addItem(item)
        cost = sum(c.cost for c in candidates)
        self.status.setText(f'ได้ {ok} / {len(candidates)} แบบ · ค่าใช้จ่ายประมาณ ${cost:.4f} '
                            '— ดับเบิลคลิกแบบที่ชอบเพื่อเพิ่มแล้วแก้รูปต่อ')
        if ok and not self.name.text():
            self.name.setText(next(c.icon.name for c in candidates if c.icon is not None))

    def _selected(self, row: int):
        ok = self.selected() is not None
        self.add_btn.setEnabled(ok)
        self.edit_btn.setEnabled(ok)

    def selected(self) -> ai.Candidate | None:
        item = self.results.currentItem()
        if item is None or not item.isSelected():
            return None
        c = self.candidates[item.data(Qt.ItemDataRole.UserRole)]
        return c if c.icon is not None else None

    def _finish(self, edit: bool):
        c = self.selected()
        name = self.name.text().strip()
        if c is None:
            return
        if not CLASS_NAME.match(name or '-'):
            self.status.setText('ชื่อคลาสใช้ได้แค่ A-Z a-z 0-9 _ -')
            return
        c.icon.name = name
        c.icon.tags = [name]
        c.icon.source = f'{c.icon.source}: {self.prompt.toPlainText().strip()[:200]}'
        self.edit_after = edit
        self.accept()
