#!/usr/bin/env python3
"""สร้างแพ็กเกจ .deb ของ Kanok — รวม Python และไลบรารีทั้งหมดไว้ที่ /usr/lib/kanok

  python3 packaging/build_deb.py                 → dist/kanok_<รุ่น>_amd64.deb
  python3 packaging/build_deb.py --keep-stage    เก็บโฟลเดอร์ที่ประกอบไว้ดู (~/.cache/kanok-build)

ไม่พึ่ง Python ของระบบ: ใช้ CPython แบบ standalone (python-build-standalone ผ่าน uv ซึ่งตรวจ checksum ให้)
แล้วติดตั้งแพ็กเกจตามรุ่นที่ทดสอบแล้วใน requirements.lock — ติดตั้งได้บน Ubuntu 22.04+, Debian 12+, Mint 21+
ตัด Qt ส่วนที่โปรแกรมไม่ใช้ (Quick/QML/Designer ...) และคำนวณ Depends จากไลบรารีที่ไฟล์ ELF ต้องใช้จริง

ต้องมี: uv, dpkg-deb, objdump + strip (binutils), dpkg -S (ใช้หาแพ็กเกจของไลบรารีระบบ)
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / 'packaging'
sys.path.insert(0, str(ROOT))

from kanok import __version__  # noqa: E402
from kanok.desktop_entry import desktop_text  # noqa: E402
from kanok.paths import DESKTOP_ID  # noqa: E402

PKG = 'kanok'
PY = '3.12'
LIB = Path('usr/lib/kanok')
MAINTAINER = 'Goragod Wiriya <2264492+goragodwiriya@users.noreply.github.com>'
HOMEPAGE = 'https://goragodwiriya.github.io/kanok/'
ICON_SIZES = (16, 22, 24, 32, 48, 64, 128, 256, 512)

QT_MODULES = {'QtCore', 'QtGui', 'QtWidgets', 'QtSvg'}          # PySide6 ที่โปรแกรม import
QT_PLUGINS = {                                                  # ไม่อยู่ในรายการนี้ = ลบ
    'platforms': {'libqxcb.so', 'libqwayland.so', 'libqoffscreen.so', 'libqminimal.so'},
    'platformthemes': None,                                     # None = ทั้งโฟลเดอร์
    'platforminputcontexts': {'libcomposeplatforminputcontextplugin.so', 'libibusplatforminputcontextplugin.so'},
    'iconengines': None,
    'imageformats': {'libqgif.so', 'libqico.so', 'libqjpeg.so', 'libqsvg.so', 'libqwebp.so', 'libqtiff.so',
                     'libqtga.so', 'libqwbmp.so', 'libqicns.so'},
    'xcbglintegrations': None,
    'wayland-decoration-client': None,
    'wayland-graphics-integration-client': None,
    'wayland-shell-integration': None,
}
PYSIDE_KEEP = {'__init__.py', '_config.py', '_git_pyside_version.py', 'py.typed', 'PySide6_Essentials.json',
               'support', 'Qt', 'lib'}
STDLIB_DROP = ('test', 'idlelib', 'tkinter', 'turtledemo', 'turtle.py', 'ensurepip', 'lib2to3', 'pydoc_data')
T64 = re.compile(r'^(.*)t64$')

# .pyc สร้างตอนติดตั้ง (ไม่อยู่ในแพ็กเกจ) และลบก่อนถอน/อัปเกรด — โฟลเดอร์จึงว่างให้ dpkg ลบได้
POSTINST = f'''#!/bin/sh
set -e
if [ "$1" = configure ]; then
    /{LIB}/python/bin/python3 -I -m compileall -q -j0 /{LIB} >/dev/null 2>&1 || true
fi
'''
PRERM = f'''#!/bin/sh
set -e
find /{LIB} -type d -name __pycache__ -prune -exec rm -rf {{}} + 2>/dev/null || true
'''


def run(*cmd, **kw) -> str:
    return subprocess.run([str(c) for c in cmd], check=True, text=True, capture_output=True, **kw).stdout


def say(text: str) -> None:
    print(f'==> {text}', flush=True)


def standalone_python() -> Path:
    """CPython แบบ standalone ของ uv (ดาวน์โหลดครั้งแรก uv ตรวจ sha256) → โฟลเดอร์ prefix"""
    run('uv', 'python', 'install', PY)
    exe = Path(run('uv', 'python', 'find', '--managed-python', PY).strip())
    prefix = exe.resolve().parent.parent
    if not (prefix / 'lib' / f'python{PY}' / 'os.py').is_file():
        sys.exit(f'ไม่พบ Python standalone ที่ {prefix}')
    return prefix


def site_packages(py_root: Path) -> Path:
    return py_root / 'lib' / f'python{PY}' / 'site-packages'


def install_python(stage: Path) -> Path:
    py_root = stage / LIB / 'python'
    say(f'Python {PY} (standalone) → {py_root}')
    shutil.copytree(standalone_python(), py_root, symlinks=True)
    std = py_root / 'lib' / f'python{PY}'
    (std / 'EXTERNALLY-MANAGED').unlink(missing_ok=True)
    say('แพ็กเกจตาม requirements.lock')
    run('uv', 'pip', 'install', '--python', py_root / 'bin' / 'python3', '--link-mode', 'copy',
        '--break-system-packages', '--no-progress', '-r', HERE / 'requirements.lock')
    return py_root


def prune(py_root: Path) -> None:
    say('ตัดส่วนที่ไม่ใช้')
    std = py_root / 'lib' / f'python{PY}'
    for name in STDLIB_DROP:
        _remove(std / name)
    for so in (std / 'lib-dynload').glob('_tkinter*'):
        so.unlink()
    for pattern in ('libtcl*', 'libtk*', 'tcl*', 'tk*', 'itcl*', 'thread*', 'pkgconfig'):
        for p in (py_root / 'lib').glob(pattern):
            _remove(p)
    for p in (py_root / 'bin').iterdir():           # เหลือแค่ python — สคริปต์อื่น (pip, pyside6-*, ttx) ชี้ path ตอน build
        if not re.fullmatch(r'python3?(\.\d+)?', p.name):
            _remove(p)
    for p in (py_root / 'lib').glob('libpython3*'):   # ตัว python ลิงก์ libpython แบบ static ไฟล์ .so มีไว้ให้โปรแกรมฝังเท่านั้น
        _remove(p)
    _remove(py_root / 'include')
    _remove(py_root / 'share')
    for p in std.glob('config-*'):
        _remove(p)
    site = site_packages(py_root)
    for p in list(site.glob('pip')) + list(site.glob('pip-*.dist-info')):
        _remove(p)

    pyside = site / 'PySide6'
    for item in pyside.iterdir():
        keep = (item.name in PYSIDE_KEEP or item.name.startswith('libpyside6.abi3')
                or item.name.split('.')[0] in QT_MODULES and item.name.endswith('.abi3.so'))
        if not keep:
            _remove(item)
    qt = pyside / 'Qt'
    for name in ('qml', 'metatypes', 'translations', 'libexec'):
        _remove(qt / name)
    for folder in (qt / 'plugins').iterdir():
        wanted = QT_PLUGINS.get(folder.name, set())
        if wanted is None:
            continue
        if not wanted:
            _remove(folder)
            continue
        for f in folder.iterdir():
            if f.name not in wanted:
                f.unlink()
    for p in (site / 'shiboken6').glob('*.pyi'):
        p.unlink()
    for p in site.rglob('__pycache__'):
        _remove(p)
    _prune_qt_libs(pyside)


def _prune_qt_libs(pyside: Path) -> None:
    """เก็บเฉพาะไลบรารีใน Qt/lib ที่โมดูลและปลั๊กอินที่เหลือต้องใช้ (ไล่ NEEDED ต่อกันจนครบ)"""
    lib = pyside / 'Qt' / 'lib'
    by_name = {p.name: p for p in lib.iterdir()}
    todo = [p for p in pyside.rglob('*.so*') if p.parent != lib and p.is_file()]
    todo += list((pyside.parent / 'shiboken6').glob('*.so*'))
    needed: set[str] = set()
    while todo:
        for name in _needed(todo.pop()):
            if name in by_name and name not in needed:
                needed.add(name)
                todo.append(by_name[name])
    for name, p in by_name.items():
        if name not in needed and not p.is_symlink():
            p.unlink()
    for name, p in by_name.items():                  # symlink ที่ปลายทางถูกลบ
        if p.is_symlink() and not p.exists():
            p.unlink()


def _remove(p: Path) -> None:
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.is_dir():
        shutil.rmtree(p)


def _is_elf(p: Path) -> bool:
    try:
        with p.open('rb') as f:
            return f.read(4) == b'\x7fELF'
    except OSError:
        return False


def _needed(p: Path) -> list[str]:
    out = subprocess.run(['objdump', '-p', str(p)], capture_output=True, text=True).stdout
    return re.findall(r'^\s*NEEDED\s+(\S+)', out, re.M)


def install_app(stage: Path, py_root: Path) -> None:
    say('ตัวโปรแกรม')
    app = stage / LIB / 'app'
    shutil.copytree(ROOT / 'kanok', app / 'kanok', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copytree(ROOT / 'assets', app / 'assets')
    # site-packages → ../../../../app = /usr/lib/kanok/app (path สัมพัทธ์ ย้ายทั้งโฟลเดอร์ไปที่อื่นก็ยังใช้ได้)
    (site_packages(py_root) / 'kanok.pth').write_text('../../../../app\n')


def install_desktop(stage: Path, py_root: Path) -> None:
    say('คำสั่ง เมนู ไอคอน คู่มือ')
    usr = stage / 'usr'
    launcher = usr / 'bin' / PKG
    launcher.parent.mkdir(parents=True)
    launcher.write_text('#!/bin/sh\n'
                        '# Kanok — Python และไลบรารีทั้งหมดอยู่ใน /usr/lib/kanok (ไม่ใช้ Python ของระบบ)\n'
                        f'exec /{LIB}/python/bin/python3 -I -m kanok "$@"\n')
    launcher.chmod(0o755)
    apps = usr / 'share' / 'applications'
    apps.mkdir(parents=True)
    (apps / f'{DESKTOP_ID}.desktop').write_text(desktop_text(PKG))
    meta = usr / 'share' / 'metainfo'
    meta.mkdir(parents=True)
    shutil.copyfile(HERE / f'{DESKTOP_ID}.metainfo.xml', meta / f'{DESKTOP_ID}.metainfo.xml')

    icons = usr / 'share' / 'icons' / 'hicolor'
    svg = icons / 'scalable' / 'apps' / f'{DESKTOP_ID}.svg'
    svg.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / 'assets' / 'icon.svg', svg)
    script = ('import sys\n'
              'from PySide6.QtGui import QGuiApplication, QImage, QPainter\n'
              'from PySide6.QtSvg import QSvgRenderer\n'
              'app = QGuiApplication([])\n'
              'svg, out = QSvgRenderer(sys.argv[1]), sys.argv[2]\n'
              'for n in map(int, sys.argv[3:]):\n'
              '    img = QImage(n, n, QImage.Format.Format_ARGB32)\n'
              '    img.fill(0)\n'
              '    p = QPainter(img); svg.render(p); p.end()\n'
              f'    img.save(f"{{out}}/{{n}}x{{n}}/apps/{DESKTOP_ID}.png")\n')
    for n in ICON_SIZES:
        (icons / f'{n}x{n}' / 'apps').mkdir(parents=True)
    run(py_root / 'bin' / 'python3', '-I', '-B', '-c', script, svg, icons, *ICON_SIZES,
        env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'})

    man = usr / 'share' / 'man' / 'man1'
    man.mkdir(parents=True)
    _gzip(HERE / 'kanok.1', man / 'kanok.1.gz')
    doc = usr / 'share' / 'doc' / PKG
    doc.mkdir(parents=True)
    shutil.copyfile(HERE / 'copyright', doc / 'copyright')
    _gzip(HERE / 'changelog', doc / 'changelog.gz')


def _gzip(src: Path, dst: Path) -> None:
    with dst.open('wb') as raw, gzip.GzipFile(filename='', mode='wb', fileobj=raw, compresslevel=9, mtime=0) as f:
        f.write(src.read_bytes())


def normalize(stage: Path) -> None:
    """ไม่ใส่ .pyc (postinst คอมไพล์) · ตัดข้อมูล debug ของไลบรารี · สิทธิ์: ไฟล์ใน bin 755 นอกนั้น 644"""
    for p in list(stage.rglob('__pycache__')):
        _remove(p)
    libs = [p for p in stage.rglob('*.so*') if p.is_file() and not p.is_symlink() and _is_elf(p)]
    for p in libs:
        subprocess.run(['strip', '--strip-unneeded', str(p)], check=True)   # ตัว python เองไม่แตะ (strip เตือนเรื่อง layout)
    for dirpath, dirnames, filenames in os.walk(stage):
        os.chmod(dirpath, 0o755)
        for name in filenames:
            p = Path(dirpath) / name
            if not p.is_symlink():
                p.chmod(0o755 if Path(dirpath).name == 'bin' else 0o644)


def depends(stage: Path) -> list[str]:
    """ไลบรารีที่ ELF ในแพ็กเกจต้องใช้แต่ไม่ได้รวมมา → แพ็กเกจของระบบที่ให้ไลบรารีนั้น"""
    say('คำนวณ Depends')
    elves = [p for p in stage.rglob('*') if p.is_file() and not p.is_symlink() and _is_elf(p)]
    provided = {p.name for p in stage.rglob('*.so*')}
    wanted: dict[str, set[str]] = {}
    for p in elves:
        for name in _needed(p):
            if name.rsplit('/', 1)[-1] not in provided:          # libpython3.so อ้าง $ORIGIN/../lib/...
                wanted.setdefault(name, set()).add(str(p.relative_to(stage)))
    cache = run('ldconfig', '-p')
    packages: set[str] = set()
    missing = []
    for name, users in sorted(wanted.items()):
        m = re.search(rf'^\s*{re.escape(name)} \(libc6,x86-64[^)]*\) => (\S+)', cache, re.M)
        if not m:
            missing.append(f'{name} (ใช้โดย {", ".join(sorted(users)[:3])})')
            continue
        path = Path(m.group(1))
        owner = ''
        for candidate in (path, path.resolve()):
            r = subprocess.run(['dpkg', '-S', str(candidate)], capture_output=True, text=True)
            if r.returncode == 0:
                owner = r.stdout.split(':')[0].strip()
                break
        if not owner:
            missing.append(f'{name} → {path} (ไม่พบแพ็กเกจเจ้าของ)')
            continue
        packages.add(owner)
    if missing:
        sys.exit('ไลบรารีที่หาแพ็กเกจไม่ได้:\n  ' + '\n  '.join(missing))
    out = []
    for pkg in sorted(packages):
        if pkg == 'libc6':
            out.append('libc6 (>= 2.28)')                   # PySide6 ต้องการ glibc 2.28 (manylinux_2_28)
        elif m := T64.match(pkg):
            out.append(f'{pkg} | {m.group(1)}')             # ชื่อใหม่ (time64) | ชื่อเดิมบน Ubuntu 22.04/Debian 12
        else:
            out.append(pkg)
    return out + ['ca-certificates', 'fontconfig']


def control(stage: Path, deps: list[str]) -> None:
    size = sum(p.stat().st_size for p in stage.rglob('*') if p.is_file() and not p.is_symlink()) // 1024
    debian = stage / 'DEBIAN'
    debian.mkdir()
    (debian / 'control').write_text(f"""Package: {PKG}
Version: {__version__}
Architecture: amd64
Maintainer: {MAINTAINER}
Installed-Size: {size}
Depends: {', '.join(deps)}
Section: graphics
Priority: optional
Homepage: {HOMEPAGE}
Description: icon font editor with pixel drawing
 Kanok draws, imports and builds icon fonts. Draw icons on a pixel grid
 (up to 128 x 128) and get smooth vector outlines, import SVG files, icon
 packs and existing fonts, trace images, compare two icon sets glyph by
 glyph, then build WOFF2, TTF and CSS or export icons as SVG, PNG and ICO.
 .
 This package bundles its own Python interpreter and Qt libraries in
 /usr/lib/kanok and does not use the Python of the system.
""")
    lines = []
    for p in sorted(stage.rglob('*')):
        if p.is_file() and not p.is_symlink() and 'DEBIAN' not in p.relative_to(stage).parts:
            lines.append(f'{hashlib.md5(p.read_bytes()).hexdigest()}  {p.relative_to(stage)}')
    (debian / 'md5sums').write_text('\n'.join(lines) + '\n')
    (debian / 'postinst').write_text(POSTINST)
    (debian / 'prerm').write_text(PRERM)
    for f in ('control', 'md5sums'):
        (debian / f).chmod(0o644)
    for f in ('postinst', 'prerm'):
        (debian / f).chmod(0o755)
    debian.chmod(0o755)


def main() -> int:
    ap = argparse.ArgumentParser(description='สร้างแพ็กเกจ .deb ของ Kanok')
    ap.add_argument('--out', default=str(ROOT / 'dist'), help='โฟลเดอร์ที่เขียน .deb')
    cache = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache')
    ap.add_argument('--stage', default=str(cache / 'kanok-build'),
                    help='โฟลเดอร์ประกอบ (ต้องเป็นดิสก์ Linux ที่รองรับ symlink และสิทธิ์ไฟล์)')
    ap.add_argument('--keep-stage', action='store_true')
    args = ap.parse_args()
    for tool in ('uv', 'dpkg-deb', 'objdump', 'strip', 'dpkg'):
        if not shutil.which(tool):
            sys.exit(f'ต้องมีคำสั่ง {tool}')

    name = f'{PKG}_{__version__}_amd64'
    stage = Path(args.stage) / name
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    py_root = install_python(stage)
    prune(py_root)
    install_app(stage, py_root)
    install_desktop(stage, py_root)
    normalize(stage)
    control(stage, depends(stage))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    deb = out / f'{name}.deb'
    say(f'dpkg-deb → {deb}')
    run('dpkg-deb', '--root-owner-group', '-Zxz', '--build', stage, deb)
    if not args.keep_stage:
        shutil.rmtree(stage)
    print(f'{deb}  ({deb.stat().st_size / 1e6:.1f} MB)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
