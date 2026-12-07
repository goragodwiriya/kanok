"""เพิ่ม Vector Font ในเมนูโปรแกรม (ระดับผู้ใช้ ไม่ต้องใช้ sudo)

python -m vector_font.desktop_entry

- ไอคอนลงธีม hicolor (~/.local/share/icons) ชื่อ vector-font → เมนู/dock/taskbar ใช้ไอคอนเดียวกัน
- ~/.local/share/applications/vector-font.desktop: StartupWMClass ตรงกับ WM_CLASS ของหน้าต่าง
  (bin/vector-font-gui ตั้ง RESOURCE_NAME) · TryExec ทำให้หายไปเองถ้าลบโปรแกรม
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

APP_ID = 'vector-font'
APP_DIR = Path(__file__).resolve().parent.parent
DATA_HOME = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
DESKTOP_FILE = DATA_HOME / 'applications' / f'{APP_ID}.desktop'


def install_icon() -> None:
    src = APP_DIR / 'assets' / 'icon.svg'
    base = DATA_HOME / 'icons' / 'hicolor'
    target = base / 'scalable' / 'apps'
    target.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, target / f'{APP_ID}.svg')
    if shutil.which('gtk-update-icon-cache'):
        subprocess.run(['gtk-update-icon-cache', '-q', '-t', '-f', str(base)], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def desktop_text() -> str:
    exe = APP_DIR / 'bin' / 'vector-font-gui'
    return '\n'.join([
        '[Desktop Entry]',
        'Type=Application',
        'Version=1.0',
        'Name=Vector Font',
        'GenericName=Icon Font Editor',
        'GenericName[th]=แก้ไขฟอนต์ไอคอน',
        'Comment=Build and edit icon fonts',
        'Comment[th]=สร้างและแก้ไขฟอนต์ไอคอน (IcoMoon selection.json → WOFF2 + TTF + CSS)',
        f'Exec={exe} %f',
        f'TryExec={exe}',
        f'Icon={APP_ID}',
        'Terminal=false',
        'Categories=Graphics;2DGraphics;VectorGraphics;',
        'Keywords=icon;font;svg;icomoon;ไอคอน;ฟอนต์;',
        f'StartupWMClass={APP_ID}',
        'StartupNotify=true',
    ]) + '\n'


def install() -> Path:
    install_icon()
    DESKTOP_FILE.parent.mkdir(parents=True, exist_ok=True)
    DESKTOP_FILE.write_text(desktop_text(), 'utf-8')
    DESKTOP_FILE.chmod(0o755)
    if shutil.which('update-desktop-database'):
        subprocess.run(['update-desktop-database', '-q', str(DESKTOP_FILE.parent)], check=False)
    return DESKTOP_FILE


if __name__ == '__main__':
    print(f'เมนูโปรแกรม: {install()}')
