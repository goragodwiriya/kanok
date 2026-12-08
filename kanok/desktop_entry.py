"""ไอคอนและรายการในเมนูโปรแกรม

- ติดตั้งจาก source: python -m kanok.desktop_entry → ~/.local/share (ระดับผู้ใช้ ไม่ต้องใช้ sudo)
- แพ็กเกจ .deb: packaging/build-deb.py ใช้ desktop_text() เดียวกันเขียนลง /usr/share/applications
- ชื่อไฟล์ .desktop = ชื่อไอคอน = app_id บน Wayland (paths.DESKTOP_ID) · StartupWMClass = WM_CLASS ของหน้าต่าง
  (gui.main ตั้ง RESOURCE_NAME และชื่อโปรแกรมเป็น kanok) · TryExec ทำให้รายการหายไปเองถ้าลบโปรแกรม
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .paths import APP, DESKTOP_ID, LEGACY

APP_DIR = Path(__file__).resolve().parent.parent
DATA_HOME = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
DESKTOP_FILE = DATA_HOME / 'applications' / f'{DESKTOP_ID}.desktop'
SYSTEM_DESKTOP_FILE = Path('/usr/share/applications') / f'{DESKTOP_ID}.desktop'


def packaged() -> bool:
    """ติดตั้งจากแพ็กเกจแล้ว (มีรายการในเมนูระดับระบบ) — ไม่ต้องเพิ่มระดับผู้ใช้"""
    return SYSTEM_DESKTOP_FILE.is_file()


def install_icon() -> None:
    src = APP_DIR / 'assets' / 'icon.svg'
    base = DATA_HOME / 'icons' / 'hicolor'
    target = base / 'scalable' / 'apps'
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, target / f'{DESKTOP_ID}.svg')
    (target / f'{LEGACY}.svg').unlink(missing_ok=True)
    if shutil.which('gtk-update-icon-cache'):
        subprocess.run(['gtk-update-icon-cache', '-q', '-t', '-f', str(base)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def desktop_text(exe: str | Path) -> str:
    return '\n'.join([
        '[Desktop Entry]',
        'Type=Application',
        'Version=1.5',
        'Name=Kanok',
        'GenericName=Icon Font Editor',
        'GenericName[th]=โปรแกรมทำฟอนต์ไอคอน',
        'Comment=Draw, import and build icon fonts (WOFF2, TTF, CSS)',
        'Comment[th]=วาด นำเข้า และสร้างฟอนต์ไอคอน (WOFF2, TTF, CSS)',
        f'Exec={exe} gui %f',
        f'TryExec={exe}',
        f'Icon={DESKTOP_ID}',
        'Terminal=false',
        'Categories=Graphics;2DGraphics;VectorGraphics;',
        'Keywords=icon;font;svg;webfont;woff2;pixel;ไอคอน;ฟอนต์;',
        f'StartupWMClass={APP}',
        'StartupNotify=true',
    ]) + '\n'


def install() -> Path:
    install_icon()
    DESKTOP_FILE.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP_FILE.write_text(desktop_text(APP_DIR / 'bin' / APP), 'utf-8')
    DESKTOP_FILE.chmod(0o755)
    (DESKTOP_FILE.parent / f'{LEGACY}.desktop').unlink(missing_ok=True)
    if shutil.which('update-desktop-database'):
        subprocess.run(['update-desktop-database', '-q', str(DESKTOP_FILE.parent)], check=False)
    return DESKTOP_FILE


if __name__ == '__main__':
    print(f'เมนูโปรแกรม: {install()}')
