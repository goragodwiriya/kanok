"""ตรวจฟอนต์ที่ build เทียบกับฟอนต์และ CSS ชุดเดิม (round-trip)

ใช้ก่อนนำฟอนต์ขึ้นใช้งาน: build จากต้นฉบับเดิมโดยไม่แก้อะไร ต้องได้ไอคอนครบ รูปเหมือนเดิม
และคลาสใน CSS ต้องชี้ codepoint เดิม — ถ้ามี error ห้ามนำไปใช้

ระดับผล: error = นำไปใช้ไม่ได้ · warn = ต้องจัดการก่อนเปลี่ยนไปใช้ CSS ที่สร้าง · info = รับทราบ
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from . import css
from .project import Project

# codepoint ที่ IcoMoon ใส่ไว้ให้ IE รุ่นเก่า — ตัดออกตั้งใจ (ไม่รองรับเบราว์เซอร์รุ่นเก่า)
LEGACY_CODES = {0x0, 0x1, 0x20}


@dataclass
class Finding:
    level: str       # error | warn | info
    message: str


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    stats: dict = field(default_factory=dict)

    def add(self, level: str, message: str) -> None:
        self.findings.append(Finding(level, message))

    @property
    def ok(self) -> bool:
        return not any(f.level == 'error' for f in self.findings)

    def count(self, level: str) -> int:
        return sum(1 for f in self.findings if f.level == level)

    def render(self) -> str:
        out = [f'{k}: {v}' for k, v in self.stats.items()]
        for level in ('error', 'warn', 'info'):
            items = [f.message for f in self.findings if f.level == level]
            if items:
                out.append(f'\n[{level}] {len(items)} รายการ')
                out += [f'  - {m}' for m in items]
        out.append('\nผล: ' + ('ผ่าน' if self.ok else 'ไม่ผ่าน — ห้ามนำไปใช้'))
        return '\n'.join(out)


def _mask(font: ImageFont.FreeTypeFont, char: str, size: int) -> Image.Image:
    img = Image.new('L', (int(size * 1.6), int(size * 1.4)), 0)
    ImageDraw.Draw(img).text((size * 0.2, size * 1.15), char, font=font, fill=255, anchor='ls')
    return img.point(lambda v: 255 if v >= 128 else 0)


def _ink(img: Image.Image) -> int:
    return img.histogram()[255]


def raster_diff(a: Image.Image, b: Image.Image) -> float:
    """สัดส่วนพิกเซลหมึกที่อยู่ห่างจากหมึกของอีกภาพเกิน 1 พิกเซล (0 = เหมือนกัน)

    ยอมให้ขอบเลื่อนได้ 1 พิกเซล เพราะการปัดเศษพิกัด .5 ต่างกัน 1 font unit ทำให้ขอบเส้นบางพลิก
    ทั้งที่รูปเหมือนเดิม (วัดพิกเซลตรง ๆ ได้ต่าง 3–9% ในไอคอนเส้นบาง)
    ที่ 256px: ฟอนต์ที่ build ใหม่ได้ 0% ทุกตัว, เลื่อน 2px ได้ ~5%, ส่วนหาย ~20%, ผิดตัว ~65%
    """
    grow = ImageFilter.MaxFilter(3)
    stray = _ink(ImageChops.subtract(a, b.filter(grow))) + _ink(ImageChops.subtract(b, a.filter(grow)))
    total = _ink(a) + _ink(b)
    return stray / total if total else 0.0


def verify(project: Project, ttf: bytes, ref_font: str | Path,
           ref_css: str | Path | None = None, uses_css: list[str | Path] = (),
           size: int = 256, tolerance: float = 0.01) -> Report:
    report = Report()
    for issue in project.validate():
        report.add('error', f'ต้นฉบับ: {issue}')

    new = TTFont(io.BytesIO(ttf))
    ref = TTFont(str(ref_font))
    new_cmap, ref_cmap = new.getBestCmap(), ref.getBestCmap()
    report.stats['ไอคอนในต้นฉบับ'] = len(project.icons)
    report.stats['codepoint ในฟอนต์เดิม'] = len(ref_cmap)
    report.stats['codepoint ในฟอนต์ใหม่'] = len(new_cmap)

    # 1) codepoint ครบ
    for code in sorted(set(ref_cmap) - set(new_cmap)):
        if code in LEGACY_CODES:
            report.add('info', f'ตัด U+{code:04X} ออก (codepoint ของ IE รุ่นเก่า)')
        else:
            report.add('error', f'U+{code:04X} หายจากฟอนต์ใหม่')
    for code in sorted(set(new_cmap) - set(ref_cmap)):
        report.add('warn', f'U+{code:04X} เป็น codepoint ใหม่ ฟอนต์เดิมไม่มี')

    # 2) ความกว้าง + รูปที่วาดออกมา
    new_font = ImageFont.truetype(io.BytesIO(ttf), size)
    ref_font_px = ImageFont.truetype(str(ref_font), size)
    names = {i.code: i.name for i in project.icons}
    edited = {i.code for i in project.icons if i.edited}
    diffs = []
    changed = 0
    for code in sorted(set(ref_cmap) & set(new_cmap)):
        label = f'{names.get(code, "?")} (U+{code:04X})'
        # ไอคอนที่แก้รูปด้วยตัวแก้รูป ตั้งใจให้ต่างจากของเดิม — รายงานเป็น info ไม่ใช่ error
        level = 'info' if code in edited else 'error'
        suffix = ' — แก้รูปแล้ว (ตั้งใจ)' if code in edited else ''
        ref_adv = ref['hmtx'][ref_cmap[code]][0]
        new_adv = new['hmtx'][new_cmap[code]][0]
        if ref_adv != new_adv:
            report.add(level, f'{label}: ความกว้าง {new_adv} ไม่ตรงกับของเดิม {ref_adv}{suffix}')
        diff = raster_diff(_mask(ref_font_px, chr(code), size), _mask(new_font, chr(code), size))
        if code in edited:
            changed += diff > tolerance
        else:
            diffs.append(diff)
        if diff > tolerance:
            report.add(level, f'{label}: รูปต่างจากของเดิม {diff:.1%} (เกณฑ์ {tolerance:.0%}){suffix}')
    if diffs:
        report.stats[f'ความต่างของรูป ({size}px) เฉลี่ย / สูงสุด'] = f'{sum(diffs) / len(diffs):.2%} / {max(diffs):.2%}'
    if edited:
        report.stats['ไอคอนที่แก้รูป (ไม่นับในความต่าง)'] = f'{len(edited)} ({changed} ตัวต่างจากของเดิม)'

    # 3) CSS
    if ref_css:
        _check_css(project, set(new_cmap), Path(ref_css), report)
    for path in uses_css:
        for code in sorted(css.pua_codes(Path(path).read_text(encoding='utf-8')) - set(new_cmap)):
            report.add('error', f'{Path(path).name} อ้าง \\{code:x} แต่ฟอนต์ใหม่ไม่มี')
    return report


def _check_css(project: Project, font_codes: set[int], ref_css: Path, report: Report) -> None:
    generated = {name: icon.code for icon in project.icons for name in icon.names}
    ref_classes: dict[str, css.Rule] = {}
    others: list[tuple[str, css.Rule]] = []
    for rule in css.parse(ref_css.read_text(encoding='utf-8')):
        if rule.content is None:
            continue    # กฎสไตล์อย่างเดียว ไม่กำหนดรูป
        for sel in rule.selectors:
            name = css.class_of(sel, project.prefix)
            if name is None:
                others.append((sel, rule))
            else:
                ref_classes[name] = rule

    same = 0
    for name, code in generated.items():
        rule = ref_classes.get(name)
        if rule is None:
            report.add('warn', f'.{project.prefix}{name} เป็นคลาสใหม่ {ref_css.name} ไม่มี')
        elif rule.code != code:
            report.add('error', f'.{project.prefix}{name}: {ref_css.name} ชี้ "{rule.content}" '
                                f'แต่ต้นฉบับเป็น \\{code:x}')
        else:
            same += 1
    report.stats[f'คลาสที่ตรงกับ {ref_css.name}'] = f'{same} / {len(generated)}'

    for name, rule in ref_classes.items():
        if name in generated:
            continue
        cls = f'.{project.prefix}{name}'
        if rule.code is None and rule.content.startswith('\\'):
            report.add('warn', f'{cls}: content "{rule.content}" ไม่ถูกต้อง')
        elif rule.code is None:
            report.add('info', f'{cls}: ไอคอนตัวอักษร "{rule.content}" — อยู่ใน CSS ที่เขียนมือ')
        elif rule.code in font_codes:
            report.add('warn', f'{cls}: ชื่อเรียกแทนของ \\{rule.code:x} — ต้องเพิ่มเป็นชื่อที่สองใน '
                               f'selection.json ไม่อย่างนั้นคลาสนี้จะหายเมื่อใช้ CSS ที่สร้าง')
        else:
            report.add('warn', f'{cls}: ชี้ \\{rule.code:x} ซึ่งไม่มีในฟอนต์')

    for sel, rule in others:
        if rule.code is None:
            if rule.content.startswith('\\'):
                report.add('warn', f'{sel}: content "{rule.content}" ไม่ถูกต้อง')
            continue
        if rule.code in font_codes:
            report.add('info', f'{sel}: ใช้ \\{rule.code:x} — selector แบบนี้อยู่ใน CSS ที่เขียนมือ')
        else:
            report.add('error', f'{sel}: ชี้ \\{rule.code:x} ซึ่งไม่มีในฟอนต์ใหม่')
