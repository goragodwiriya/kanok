"""ที่เก็บข้อมูลของโปรแกรมตามมาตรฐาน XDG และการย้ายของจากชื่อเดิม (vector-font) ครั้งแรกที่เปิด

- ค่าตั้ง:  ~/.config/kanok          (gui.conf ของ QSettings, ai.json สิทธิ์ 600)
- ข้อมูล:   ~/.local/share/kanok      (output, preview, venv ของการติดตั้งจาก source)
- แคช:     ~/.cache/kanok            (ไอคอนของธีม สร้างใหม่ได้เสมอ)
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

APP = 'kanok'
LEGACY = 'vector-font'
DESKTOP_ID = 'io.github.goragodwiriya.kanok'   # ชื่อไฟล์ .desktop, ไอคอน, AppStream id และ app_id บน Wayland


def _base(var: str, default: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / default)


def config_dir() -> Path:
    return _base('XDG_CONFIG_HOME', '.config') / APP


def data_dir() -> Path:
    return _base('XDG_DATA_HOME', '.local/share') / APP


def cache_dir() -> Path:
    return _base('XDG_CACHE_HOME', '.cache') / APP


def migrate() -> list[str]:
    """ย้ายค่าตั้งและข้อมูลจากชื่อเดิม — ทำซ้ำได้ ไม่ทับของที่มีอยู่แล้ว คืนรายการสิ่งที่ย้าย

    ไม่ย้าย venv เพราะโปรแกรมอาจกำลังรันจาก venv นั้น (install.sh ย้ายให้) · แคชเดิมลบทิ้ง สร้างใหม่ได้
    """
    moved: list[str] = []
    old_data = _base('XDG_DATA_HOME', '.local/share') / LEGACY
    pairs = [(_base('XDG_CONFIG_HOME', '.config') / LEGACY, config_dir(), ()),
             (old_data, data_dir(), ('venv',))]
    for old, new, keep in pairs:
        if not old.is_dir():
            continue
        if not new.exists():
            new.mkdir(parents=True)
            new.chmod(old.stat().st_mode & 0o777)      # โฟลเดอร์ค่าตั้งเดิมเป็น 700 (มี API key)
        for item in old.iterdir():
            target = new / item.name
            if item.name in keep or target.exists():
                continue
            os.replace(item, target)                    # ดิสก์เดียวกัน: สิทธิ์ไฟล์ (600) ติดไปด้วย
            moved.append(str(target))
        if not any(old.iterdir()):
            old.rmdir()
    conf = config_dir() / 'gui.conf'
    if moved and conf.is_file():                        # path ของ output ที่บันทึกไว้ชี้ไปที่ใหม่
        text = conf.read_text('utf-8')
        fixed = text.replace(str(old_data) + '/', str(data_dir()) + '/')
        if fixed != text:
            conf.write_text(fixed, 'utf-8')
    shutil.rmtree(_base('XDG_CACHE_HOME', '.cache') / LEGACY, ignore_errors=True)
    return moved
