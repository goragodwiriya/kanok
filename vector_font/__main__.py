"""คำสั่ง vector-font

  vector-font info   <selection.json>
  vector-font build  <selection.json> [-o output] [--font-url fonts/]
  vector-font verify <selection.json> --ref-font <ttf> [--ref-css fonts.css] [--uses-css x.css ...] [-o output]

build เขียนผลลงโฟลเดอร์ output เท่านั้น ไม่แตะโปรเจ็คที่ใช้ฟอนต์
การนำไปใช้จริง (คัดลอกเข้า adminframework + sync) เป็นขั้นตอนแยกที่ต้องสั่งเอง
"""
from __future__ import annotations

import argparse
import collections
import sys

from . import __version__, build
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog='vector-font',
                                 description='สร้างและตรวจฟอนต์ไอคอนจาก selection.json ของ IcoMoon')
    ap.add_argument('--version', action='version', version=__version__)
    sub = ap.add_subparsers(dest='cmd', required=True)

    p = sub.add_parser('info', help='สรุปข้อมูลและปัญหาของต้นฉบับ')
    p.add_argument('selection')
    p.set_defaults(func=cmd_info)

    p = sub.add_parser('build', help='สร้าง TTF + WOFF2 + CSS ลงโฟลเดอร์ output')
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

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as e:
        print(f'ผิดพลาด: {e}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
