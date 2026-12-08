"""คำสั่ง kanok

  kanok [selection.json]       เปิดหน้าต่างโปรแกรม (เหมือน kanok gui)
  kanok info    <selection.json>
  kanok new     <selection.json> --family <ชื่อ> [--prefix icon-]
  kanok add     <selection.json> <แหล่ง...> -o <selection.json> [--keep-codes] [--names-css x.css]
  kanok preview <selection.json> [-o preview.html]
  kanok demo    <selection.json> [-o index.html] [--css-href fonts.css]
  kanok build   <selection.json> [-o output] [--font-url fonts/]
  kanok verify  <selection.json> --ref-font <ttf> [--ref-css fonts.css] [--uses-css x.css ...] [-o output]
  kanok deploy  <selection.json> --css <fonts.css> [--fonts-dir dir] [--demo index.html] [--uses-css x.css ...] [--yes]
  kanok export  <selection.json> -o <โฟลเดอร์> [--svg] [--png 32 --png 64] [--ico 16 --ico 32] [--icon ชื่อ ...]

build เขียนผลลงโฟลเดอร์ output เท่านั้น ไม่แตะโปรเจ็คที่ใช้ฟอนต์
add เขียนผลลงไฟล์ที่ระบุใน -o เสมอ (ไม่เขียนทับต้นฉบับโดยไม่ตั้งใจ — จะเขียนทับให้ใส่ -o เป็นไฟล์เดิม)
การนำไปใช้กับโปรเจ็ค (deploy) เป็นขั้นตอนแยกที่ต้องสั่งเอง และแสดงสิ่งที่จะเปลี่ยนก่อนเขียนเสมอ
"""
from __future__ import annotations

import argparse
import collections
import sys
from pathlib import Path

from . import __version__, build, preview
from .project import Project
from .verify import verify


def cmd_info(args) -> int:
    project = Project.load(args.selection)
    m = project.metrics
    icons = project.icons
    codes = [i.code for i in icons]
    print(f'font-family : {project.family}')
    print(f'prefix      : {project.prefix}')
    print(f'em          : {m.em} (ascent {m.ascent}, descent {m.descent}, scale {m.scale:g})')
    print(f'icons       : {len(icons)} (ชื่อเรียกแทน {sum(len(i.names) - 1 for i in icons)})')
    if codes:
        print(f'codepoints  : U+{min(codes):04X} – U+{max(codes):04X}')
    grids = collections.Counter(i.grid for i in icons)
    print('grid        : ' + ', '.join(f'{g} × {n}' for g, n in sorted(grids.items())))
    issues = project.validate()
    print(f'ปัญหา       : {len(issues)}')
    for issue in issues:
        print(f'  - {issue}')
    return 1 if issues else 0


def cmd_new(args) -> int:
    out = Path(args.selection)
    if out.exists():
        print(f'ผิดพลาด: มีไฟล์ {out} อยู่แล้ว', file=sys.stderr)
        return 2
    Project.new(args.family, args.prefix, args.em, args.baseline).save(out)
    print(out)
    return 0


def cmd_add(args) -> int:
    from .importer import import_sources     # ต้องมี picosvg/skia-pathops (ติดตั้งด้วย install.sh)

    project = Project.load(args.selection)
    result = import_sources(args.sources, project.height, args.names_css, args.ascent)
    for note in result.notes:
        print(f'  · {note}')
    added = project.add_icons(result.icons, keep_codes=args.keep_codes)
    for icon, notes in added:
        print(f'+ {", ".join(icon.names):32} \\{icon.code:x}  กว้าง {icon.width:g}')
        for n in notes:
            print(f'    ! {n}')
    for err in result.errors:
        print(f'x {err}', file=sys.stderr)
    issues = project.validate()
    for issue in issues:
        print(f'x {issue}', file=sys.stderr)
    print(f'เพิ่ม {len(added)} ไอคอน, นำเข้าไม่ได้ {len(result.errors)} รายการ')
    if issues:
        print('ไม่บันทึก — ต้นฉบับมีปัญหา', file=sys.stderr)
        return 1
    if added:
        project.save(args.out)
        print(args.out)
        if args.preview:
            Path(args.preview).write_text(
                preview.render(project, {icon.code for icon, _ in added}), encoding='utf-8')
            print(args.preview)
    return 1 if result.errors else 0


def cmd_preview(args) -> int:
    project = Project.load(args.selection)
    out = Path(args.out or Path(args.selection).with_suffix('.html').name)
    out.write_text(preview.render(project), encoding='utf-8')
    print(out)
    return 0


def cmd_demo(args) -> int:
    from . import demo
    project = Project.load(args.selection)
    result = build.build(project)
    out = Path(args.out or 'index.html')
    out.write_text(demo.render(project, result.woff2, result.version, args.css_href), encoding='utf-8')
    print(out)
    return 0


def cmd_deploy(args) -> int:
    from . import deploy
    project = Project.load(args.selection)
    p = deploy.plan(project, args.css, args.fonts_dir, args.font_url, args.uses_css, args.demo)
    if p.report is not None:
        print(p.report.render())
        print()
    print(p.describe())
    if not p.files:
        print('ไม่มีอะไรเปลี่ยน')
        return 0
    if not args.yes:
        print('\nยังไม่ได้เขียนไฟล์ — ใส่ --yes เพื่อนำไปใช้จริง')
        return 0 if p.ok else 1
    for path in deploy.apply(p, force=args.force):
        print(f'เขียน {path}')
    return 0


def cmd_build(args) -> int:
    project = Project.load(args.selection)
    result = build.build(project, args.font_url)
    for path in build.write(result, project, args.out):
        print(path)
    print(f'version (cache-bust): {result.version}')
    return 0


def cmd_verify(args) -> int:
    project = Project.load(args.selection)
    result = build.build(project, args.font_url)
    report = verify(project, result.ttf, args.ref_font, args.ref_css, args.uses_css,
                    size=args.size, tolerance=args.tolerance)
    print(report.render())
    if args.out and report.ok:
        for path in build.write(result, project, args.out):
            print(path)
    return 0 if report.ok else 1


def cmd_export(args) -> int:
    import os
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')   # วาดลง QImage ไม่ต้องมีจอ
    from . import export
    project = Project.load(args.selection)
    icons = project.icons
    if args.icon:
        wanted = set(args.icon)
        icons = [i for i in icons if wanted & set(i.names) or f'{i.code:x}' in wanted]
        missing = wanted - {n for i in icons for n in i.names} - {f'{i.code:x}' for i in icons}
        if missing:
            print(f'ไม่พบ: {", ".join(sorted(missing))}', file=sys.stderr)
            return 1
    svg = args.svg or not (args.png or args.ico)
    opts = export.ExportOptions(svg=svg, png_sizes=args.png or [], ico_sizes=args.ico or [], color=args.color,
                                background=args.background, padding=args.padding / 100, crop=args.crop,
                                names=args.names)
    files = export.export_icons(project, icons, args.output, opts)
    print(f'เขียน {len(files)} ไฟล์ ({len(icons)} ไอคอน) ที่ {args.output}')
    return 0


def cmd_gui(args) -> int:
    try:
        from .gui import main as gui_main
    except ImportError as e:
        print(f'เปิดหน้าต่างไม่ได้ ({e}) — ต้องมี PySide6 (ติดตั้งด้วย ./install.sh)', file=sys.stderr)
        return 1
    return gui_main([args.selection] if args.selection else [])


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv or (len(argv) == 1 and argv[0].endswith('.json')):
        argv = ['gui', *argv]                       # kanok / kanok selection.json = เปิดหน้าต่าง
    ap = argparse.ArgumentParser(prog='kanok',
                                 description='Kanok — วาด นำเข้า และสร้างฟอนต์ไอคอน (selection.json → WOFF2 + TTF + CSS)')
    ap.add_argument('--version', action='version', version=__version__)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('gui', help='เปิดหน้าต่างโปรแกรม')
    p.add_argument('selection', nargs='?', help='ชุดไอคอนที่จะเปิด')
    p.set_defaults(func=cmd_gui)

    p = sub.add_parser('info', help='สรุปข้อมูลและปัญหาของต้นฉบับ')
    p.add_argument('selection')
    p.set_defaults(func=cmd_info)

    p = sub.add_parser('new', help='สร้างชุดไอคอนใหม่ว่าง ๆ')
    p.add_argument('selection', help='ไฟล์ selection.json ที่จะสร้าง')
    p.add_argument('--family', required=True, help='ชื่อ font-family')
    p.add_argument('--prefix', default='icon-', help='คำนำหน้าคลาส')
    p.add_argument('--em', type=int, default=1024)
    p.add_argument('--baseline', type=float, default=6.25, help='ระยะใต้เส้นฐาน (%% ของ em)')
    p.set_defaults(func=cmd_new)

    p = sub.add_parser('add', help='นำเข้าไอคอนจาก SVG/โฟลเดอร์/zip/ฟอนต์/selection.json')
    p.add_argument('selection', help='ชุดไอคอนที่จะเพิ่มเข้าไป')
    p.add_argument('sources', nargs='+', help='ไฟล์หรือโฟลเดอร์ต้นทาง')
    p.add_argument('-o', '--out', required=True, help='ไฟล์ selection.json ที่จะบันทึก')
    p.add_argument('--keep-codes', action='store_true',
                   help='ใช้ codepoint จากต้นทาง (ฟอนต์/selection.json) ถ้าไม่ชนกับของเดิม')
    p.add_argument('--names-css', action='append', default=[],
                   help='CSS ที่มากับฟอนต์ ใช้อ่านชื่อไอคอน (ใส่ได้หลายครั้ง)')
    p.add_argument('--ascent', type=float, help='กำหนดกรอบ em ของฟอนต์ต้นทางเอง (font unit)')
    p.add_argument('--preview', help='เขียนหน้า HTML แสดงผล (ไอคอนที่เพิ่มมีกรอบสีฟ้า)')
    p.set_defaults(func=cmd_add)

    p = sub.add_parser('preview', help='เขียนหน้า HTML แสดงไอคอนทั้งชุด')
    p.add_argument('selection')
    p.add_argument('-o', '--out')
    p.set_defaults(func=cmd_preview)

    p = sub.add_parser('demo', help='เขียนหน้าตัวอย่างไอคอน (HTML ไฟล์เดียว ฝังฟอนต์ในตัว)')
    p.add_argument('selection')
    p.add_argument('-o', '--out', help='ไฟล์ที่จะเขียน (ค่าเริ่มต้น index.html)')
    p.add_argument('--css-href', default='fonts.css', help='path ของ CSS ที่แสดงในตัวอย่างวิธีใช้')
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser('build', help='สร้าง TTF + WOFF2 + CSS + หน้าตัวอย่าง ลงโฟลเดอร์ output')
    p.add_argument('selection')
    p.add_argument('-o', '--out', default='output')
    p.add_argument('--font-url', default='fonts/', help='path ของไฟล์ฟอนต์ที่เขียนใน CSS')
    p.set_defaults(func=cmd_build)

    p = sub.add_parser('verify', help='build แล้วเทียบกับฟอนต์และ CSS ชุดเดิม')
    p.add_argument('selection')
    p.add_argument('--ref-font', required=True, help='ฟอนต์ชุดเดิม (.ttf)')
    p.add_argument('--ref-css', help='CSS ที่กำหนดคลาสไอคอนชุดเดิม')
    p.add_argument('--uses-css', action='append', default=[],
                   help='CSS อื่นที่อ้าง codepoint ตรง ๆ (ใส่ได้หลายครั้ง)')
    p.add_argument('--size', type=int, default=256, help='ขนาดพิกเซลที่ใช้เทียบรูป')
    p.add_argument('--tolerance', type=float, default=0.01, help='ความต่างของรูปที่ยอมได้ (0–1)')
    p.add_argument('--font-url', default='fonts/')
    p.add_argument('-o', '--out', help='เขียนผล build ลงโฟลเดอร์นี้เมื่อผ่าน')
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser('deploy', help='นำฟอนต์ไปใช้กับโปรเจ็ค: ตรวจเทียบของเดิม แล้วเขียนฟอนต์ + CSS + หน้าตัวอย่าง')
    p.add_argument('selection')
    p.add_argument('--css', required=True,
                   help='CSS ของโปรเจ็ค — ไฟล์ที่ Kanok สร้าง (เขียนทับทั้งไฟล์) หรือไฟล์ที่มีช่วง '
                        '/* BEGIN kanok <ชื่อ> */ … /* END … */ (แทนเฉพาะช่วง)')
    p.add_argument('--fonts-dir', help='โฟลเดอร์ฟอนต์ (ค่าเริ่มต้น: fonts/ ข้าง CSS)')
    p.add_argument('--demo', help='หน้าตัวอย่างไอคอน (ค่าเริ่มต้น: index.html ข้าง CSS)')
    p.add_argument('--font-url', default='fonts/')
    p.add_argument('--uses-css', action='append', default=[], help='CSS อื่นที่อ้าง codepoint ตรง ๆ (ใส่ได้หลายครั้ง)')
    p.add_argument('--yes', action='store_true', help='เขียนไฟล์จริง (ไม่ใส่ = แสดงสิ่งที่จะเปลี่ยนเท่านั้น)')
    p.add_argument('--force', action='store_true', help='เขียนแม้ตรวจเทียบไม่ผ่าน')
    p.set_defaults(func=cmd_deploy)

    p = sub.add_parser('export', help='ส่งออกไอคอนทีละตัวเป็น SVG / PNG / ICO')
    p.add_argument('selection')
    p.add_argument('-o', '--output', required=True, help='โฟลเดอร์ปลายทาง')
    p.add_argument('--svg', action='store_true', help='ส่งออก SVG (ค่าเริ่มต้นถ้าไม่ระบุชนิดอื่น)')
    p.add_argument('--png', type=int, action='append', metavar='ขนาด', help='PNG ขนาดนี้ (ใส่ซ้ำได้)')
    p.add_argument('--ico', type=int, action='append', metavar='ขนาด', help='ขนาดใน ICO (ใส่ซ้ำได้ สูงสุด 256)')
    p.add_argument('--icon', action='append', metavar='ชื่อ', help='เฉพาะไอคอนนี้ (ชื่อหรือ codepoint hex ใส่ซ้ำได้)')
    p.add_argument('--color', default='#000000')
    p.add_argument('--background', help='สีพื้น (ไม่ใส่ = โปร่งใส)')
    p.add_argument('--padding', type=float, default=0, help='เว้นขอบเป็น %% ของกรอบ')
    p.add_argument('--crop', action='store_true', help='ตัดพอดีรูปแทนกรอบไอคอน')
    p.add_argument('--names', choices=['class', 'name', 'code'], default='class', help='ตั้งชื่อไฟล์ตาม')
    p.set_defaults(func=cmd_export)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as e:
        print(f'ผิดพลาด: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
