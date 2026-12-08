"""กล่องข้อความภาษาไทย — Qt ไม่มีคำแปลไทยของปุ่มมาตรฐาน (Yes/No/Save) จึงตั้งข้อความปุ่มเอง

ใช้แทน QMessageBox.question/information/warning/critical ทั้งโปรแกรม (ทดสอบแทนที่ฟังก์ชันในโมดูลนี้ได้)
"""
from __future__ import annotations

from PySide6.QtWidgets import QMessageBox

from . import theme

_ICONS = {'info': ('info', 'accent'), 'warn': ('triangle-alert', 'warning'), 'error': ('circle-x', 'danger'),
          'question': ('info', 'accent')}


def _box(parent, kind: str, title: str, text: str) -> QMessageBox:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setText(text)
    name, tone = _ICONS[kind]
    box.setIconPixmap(theme.icon(name, tone).pixmap(36, 36))
    return box


def confirm(parent, title: str, text: str, yes: str = 'ตกลง', no: str = 'ยกเลิก', danger: bool = False) -> bool:
    box = _box(parent, 'warn' if danger else 'question', title, text)
    ok = box.addButton(yes, QMessageBox.ButtonRole.AcceptRole)
    cancel = box.addButton(no, QMessageBox.ButtonRole.RejectRole)
    theme.styled(ok, danger=True) if danger else theme.styled(ok, primary=True)
    box.setDefaultButton(cancel if danger else ok)
    box.exec()
    return box.clickedButton() is ok


def ask_save(parent) -> str:
    """'save' | 'discard' | 'cancel'"""
    box = _box(parent, 'question', 'ยังไม่บันทึก', 'บันทึกการแก้ไขก่อนไหม')
    save = box.addButton('บันทึก', QMessageBox.ButtonRole.AcceptRole)
    discard = box.addButton('ไม่บันทึก', QMessageBox.ButtonRole.DestructiveRole)
    box.addButton('ยกเลิก', QMessageBox.ButtonRole.RejectRole)
    theme.styled(save, primary=True)
    box.setDefaultButton(save)
    box.exec()
    clicked = box.clickedButton()
    return 'save' if clicked is save else 'discard' if clicked is discard else 'cancel'


def _notify(kind: str, parent, title: str, text: str) -> None:
    box = _box(parent, kind, title, text)
    theme.styled(box.addButton('ตกลง', QMessageBox.ButtonRole.AcceptRole), primary=True)
    box.exec()


def info(parent, title: str, text: str) -> None:
    _notify('info', parent, title, text)


def warn(parent, title: str, text: str) -> None:
    _notify('warn', parent, title, text)


def error(parent, title: str, text: str) -> None:
    _notify('error', parent, title, text)
