"""โปรเจ็คฟอนต์ไอคอนรูปแบบ IcoMoon (selection.json)

เก็บข้อมูลดิบทั้งก้อนไว้ แล้วอ่านผ่าน property — บันทึกกลับได้โดยฟิลด์ที่โปรแกรมไม่รู้จักไม่หาย
(ไฟล์ที่บันทึกยังเปิดใน icomoon.io ได้)

พิกัดในไฟล์: ไอคอนสูง `height` หน่วย (ปกติ 1024) แกน y ชี้ลงแบบ SVG
ชื่อคลาสหลายชื่อของไอคอนเดียวเขียนคั่นด้วย "," ใน properties.name แบบเดียวกับที่ IcoMoon ใช้
"""
from __future__ import annotations

import collections
import json
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

CLASS_NAME = re.compile(r'^[A-Za-z0-9_-]+$')
PATH_DATA = re.compile(r'^[MmZzLlHhVvCcSsQqTtAa0-9eE.,+\-\s]*$')   # อักขระที่ path data ใช้ได้
MAX_CODE = 0x10FFFF
FIRST_CODE = 0xE900          # codepoint แรกที่ IcoMoon ใช้
PUA_END = 0xF8FF             # ท้าย Private Use Area ของ BMP
PUA_A = 0xF0000              # Supplementary PUA-A ใช้ต่อเมื่อ BMP เต็ม
META_KEY = 'vectorFont'      # ข้อมูลของโปรแกรมนี้ใน selection.json (IcoMoon ไม่ใช้)


def fmt(v: float) -> str:
    """ตัวเลขทศนิยมไม่เกิน 3 ตำแหน่ง ไม่มีศูนย์ต่อท้าย (แบบที่ IcoMoon เขียนใน path)"""
    s = f'{v:.3f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def slug(text: str) -> str:
    """ทำเป็นชื่อคลาสที่ใช้ได้ (a-z 0-9 _ -)"""
    s = re.sub(r'[^a-z0-9_-]+', '-', text.strip().lower()).strip('-')
    return re.sub(r'-{2,}', '-', s)


def is_pua(code: int) -> bool:
    """อยู่ในช่วงที่โปรแกรมนี้แจก codepoint ให้ไอคอนใหม่"""
    return FIRST_CODE <= code <= PUA_END or PUA_A <= code <= 0xFFFFD


@dataclass
class IconData:
    """ไอคอนที่จะเพิ่มเข้าโปรเจ็ค (นำเข้า วาดใหม่ หรือทำสำเนา) — add_icons จัดชื่อและ codepoint ให้"""
    name: str                       # ชื่อที่เสนอ (ปรับให้ไม่ซ้ำตอนเพิ่มเข้าโปรเจ็ค)
    paths: list[str]                # path SVG ในพิกัดไอคอน
    width: float
    code: int | None = None         # codepoint จากต้นทาง (ฟอนต์/selection.json)
    grid: int = 0
    tags: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    source: str = ''
    warnings: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Metrics:
    """ระยะแนวตั้งของฟอนต์ หน่วยเป็น font unit"""
    em: int          # ขนาด em
    ascent: int      # เหนือเส้นฐาน
    descent: int     # ใต้เส้นฐาน (ค่าบวก)
    scale: float     # ตัวคูณจากพิกัดไอคอนไปเป็น font unit (em / height)


@dataclass
class Icon:
    """ไอคอนหนึ่งตัว — ห่อ dict ดิบของ selection.json"""
    raw: dict
    height: float

    @property
    def names(self) -> list[str]:
        name = str(self.raw.get('properties', {}).get('name', ''))
        return [n.strip() for n in name.split(',') if n.strip()]

    @property
    def name(self) -> str:
        names = self.names
        return names[0] if names else ''

    @property
    def code(self) -> int:
        return int(self.raw['properties']['code'])

    @property
    def width(self) -> float:
        return float(self.raw['icon'].get('width', self.height))

    @property
    def grid(self) -> int:
        return int(self.raw['icon'].get('grid') or 0)

    @property
    def paths(self) -> list[str]:
        return list(self.raw['icon'].get('paths', []))

    @property
    def tags(self) -> list[str]:
        return list(self.raw['icon'].get('tags', []))

    @property
    def edited(self) -> bool:
        """รูปถูกแก้ด้วยตัวแก้รูปของโปรแกรมนี้ (ตั้งใจให้ต่างจากฟอนต์เดิม)"""
        return bool(self.raw.get(META_KEY, {}).get('edited'))

    @property
    def multicolor(self) -> bool:
        icon = self.raw['icon']
        return bool(icon.get('isMulticolor') or icon.get('isMulticolor2'))


class Project:
    def __init__(self, raw: dict, path: Path | None = None):
        if raw.get('IcoMoonType') != 'selection' or not isinstance(raw.get('icons'), list):
            raise ValueError('ไม่ใช่ไฟล์ selection.json ของ IcoMoon')
        self.raw = raw
        self.path = path

    @classmethod
    def load(cls, path: str | Path) -> Project:
        path = Path(path)
        return cls(json.loads(path.read_text(encoding='utf-8')), path)

    @classmethod
    def new(cls, family: str, prefix: str = 'icon-', em: int = 1024, baseline: float = 6.25) -> Project:
        """ชุดไอคอนใหม่ว่าง ๆ ในรูปแบบที่ IcoMoon เปิดได้"""
        return cls({
            'IcoMoonType': 'selection',
            'icons': [],
            'height': 1024,
            'metadata': {'name': family},
            'preferences': {
                'showGlyphs': True, 'showCodes': True, 'gridSize': 16,
                'fontPref': {'prefix': prefix, 'metadata': {'fontFamily': family},
                             'metrics': {'emSize': em, 'baseline': baseline, 'whitespace': 50},
                             'embed': False},
                'imagePref': {'prefix': prefix, 'png': True, 'useClassSelector': True,
                              'color': 0, 'bgColor': 16777215, 'classSelector': '.icon'},
                'historySize': 100,
            },
        })

    def save(self, path: str | Path | None = None) -> Path:
        """บันทึกแบบ JSON บรรทัดเดียวเหมือนที่ IcoMoon เขียน

        เขียนลงไฟล์ชั่วคราวแล้วสลับ — ไฟล์เดิมไม่เสียถ้าเขียนไม่จบ (ปลายทางที่ไม่ใช่ไฟล์ธรรมดา เช่น /dev/null เขียนตรง)
        """
        path = Path(path or self.path)
        data = json.dumps(self.raw, ensure_ascii=False, separators=(',', ':'))
        if path.exists() and not path.is_file():
            path.write_text(data, encoding='utf-8')
        else:
            tmp = path.with_name(f'.{path.name}.tmp')
            tmp.write_text(data, encoding='utf-8')
            os.replace(tmp, path)
        self.path = path
        return path

    # ------------------------------------------------------------ แก้ไข

    def find(self, code: int) -> Icon | None:
        for raw in self.raw['icons']:
            if int(raw['properties']['code']) == code:
                return Icon(raw, self.height)
        return None

    def set_names(self, code: int, names: list[str]) -> None:
        """ตั้งชื่อคลาสของไอคอน (ชื่อแรก = ชื่อหลัก ที่เหลือ = ชื่อเรียกแทน) — ผิดกติกาโยน ValueError"""
        names = [n.strip() for n in names if n.strip()]
        if not names:
            raise ValueError('ต้องมีชื่ออย่างน้อย 1 ชื่อ')
        for n in names:
            if not CLASS_NAME.match(n):
                raise ValueError(f'ชื่อ "{n}" ใช้ได้แค่ A-Z a-z 0-9 _ -')
        if len(set(names)) != len(names):
            raise ValueError('มีชื่อซ้ำกันเอง')
        taken = {n for i in self.icons if i.code != code for n in i.names}
        for n in names:
            if n in taken:
                raise ValueError(f'ชื่อ "{n}" มีไอคอนอื่นใช้แล้ว')
        icon = self.find(code)
        if icon is None:
            raise KeyError(code)
        icon.raw['properties']['name'] = ', '.join(names)

    def set_glyph(self, code: int, paths: list[str], width: float) -> None:
        """เปลี่ยนรูปของไอคอน (จากตัวแก้รูป) — ทำเครื่องหมายว่าแก้แล้ว ตัวตรวจจะไม่นับว่ารูปต่างจากของเดิมเป็นความผิด"""
        if not paths or not any(d.strip() for d in paths):
            raise ValueError('ไอคอนต้องมีรูป')
        if not all(PATH_DATA.match(d) for d in paths):
            raise ValueError('path มีอักขระที่ไม่ใช่ path data')
        if width <= 0:
            raise ValueError('ความกว้างต้องมากกว่า 0')
        icon = self.find(code)
        if icon is None:
            raise KeyError(code)
        raw = icon.raw
        raw['icon']['paths'] = list(paths)
        raw['icon']['attrs'] = [{} for _ in paths]
        if 'attrs' in raw:
            raw['attrs'] = [{} for _ in paths]
        if abs(width - self.height) > 1e-6:
            raw['icon']['width'] = round(width, 3)
        else:
            raw['icon'].pop('width', None)
        raw.setdefault(META_KEY, {})['edited'] = True

    def set_tags(self, code: int, tags: list[str]) -> None:
        icon = self.find(code)
        if icon is None:
            raise KeyError(code)
        icon.raw['icon']['tags'] = [t.strip() for t in tags if t.strip()]

    def remove(self, codes: set[int]) -> int:
        """ลบไอคอนตาม codepoint — จำค่าสูงสุดไว้ เพื่อไม่ให้ codepoint ที่ลบถูกแจกซ้ำ"""
        pua = [c for c in codes if is_pua(c)]
        if pua:
            meta = self.raw.setdefault(META_KEY, {})
            meta['lastCode'] = max(meta.get('lastCode', 0), *pua)
        before = len(self.raw['icons'])
        self.raw['icons'] = [r for r in self.raw['icons'] if int(r['properties']['code']) not in codes]
        for i, r in enumerate(self.raw['icons']):
            r['iconIdx'] = i
        return before - len(self.raw['icons'])

    def set_family(self, family: str) -> None:
        family = family.strip()
        if not family:
            raise ValueError('ต้องมีชื่อ font-family')
        pref = self.raw.setdefault('preferences', {}).setdefault('fontPref', {})
        pref.setdefault('metadata', {})['fontFamily'] = family
        self.raw.setdefault('metadata', {})['name'] = family

    def set_prefix(self, prefix: str) -> None:
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_-]*', prefix):
            raise ValueError('คำนำหน้าคลาสต้องขึ้นต้นด้วยตัวอักษร และใช้ได้แค่ A-Z a-z 0-9 _ -')
        prefs = self.raw.setdefault('preferences', {})
        prefs.setdefault('fontPref', {})['prefix'] = prefix
        prefs.setdefault('imagePref', {})['prefix'] = prefix

    @property
    def font_pref(self) -> dict:
        return self.raw.get('preferences', {}).get('fontPref', {})

    @property
    def family(self) -> str:
        return (self.font_pref.get('metadata', {}).get('fontFamily')
                or self.raw.get('metadata', {}).get('name') or 'icomoon')

    @property
    def prefix(self) -> str:
        return self.font_pref.get('prefix', 'icon-')

    @property
    def height(self) -> float:
        return float(self.raw.get('height', 1024))

    @property
    def metrics(self) -> Metrics:
        m = self.font_pref.get('metrics', {})
        em = int(m.get('emSize', 1024))
        descent = round(em * float(m.get('baseline', 6.25)) / 100)
        return Metrics(em=em, ascent=em - descent, descent=descent, scale=em / self.height)

    @property
    def icons(self) -> list[Icon]:
        return [Icon(raw, self.height) for raw in self.raw['icons']]

    def baseline_shift(self, grid: int) -> float:
        """ระยะที่ไอคอนต้องเลื่อนลง (font unit) เพื่อให้เส้นฐานตรงกับเส้น grid ของไอคอน

        IcoMoon ปัดระยะ descent ให้เป็นจำนวนเต็มเท่าของช่อง grid (em / grid)
        ตรวจกับฟอนต์จริงแล้วที่ grid 14, 24, 32 (ทุกไอคอนของ Now.js ตรงกัน)
        ใช้การปัดแบบ Math.round ของ JS (ครึ่งปัดขึ้น) — grid 24: 64 / 42.67 = 1.5 → 2 ช่อง
        """
        if grid <= 0:
            return 0.0
        m = self.metrics
        unit = m.em / grid
        return math.floor(m.descent / unit + 0.5) * unit - m.descent

    def next_code(self) -> int:
        """codepoint ถัดไปสำหรับไอคอนใหม่ — ต่อจากค่าสูงสุดที่เคยใช้ ไม่เอาของที่ลบไปแล้วกลับมาใช้

        จำค่าสูงสุดไว้ใน selection.json (คีย์ vectorFont) เพราะถ้าลบไอคอนตัวท้ายไป ค่าสูงสุดในไฟล์จะลดลง
        """
        used = [i.code for i in self.icons if is_pua(i.code)]
        code = max([FIRST_CODE - 1, *used, self.raw.get(META_KEY, {}).get('lastCode', 0)]) + 1
        if PUA_END < code < PUA_A:
            code = PUA_A
        return code

    def add_icons(self, items, keep_codes: bool = False) -> list[tuple[Icon, list[str]]]:
        """เพิ่มไอคอนที่นำเข้า (importer.Imported) ต่อท้ายชุด — คืน [(ไอคอน, หมายเหตุ)]

        keep_codes: ใช้ codepoint จากต้นทาง (เช่น นำเข้าฟอนต์ทั้งชุดเป็นชุดใหม่) ถ้าชนกับของเดิมจะได้ค่าใหม่แทน
        ชื่อที่ชนกับของเดิมจะต่อท้าย -2, -3, ...
        """
        codes = {i.code for i in self.icons}
        taken = {n for i in self.icons for n in i.names}
        raws = self.raw['icons']
        next_id = max([-1, *(r.get('properties', {}).get('id', -1) for r in raws)]) + 1
        next_order = max([0, *(r.get('properties', {}).get('order', 0) for r in raws)]) + 1
        set_id = raws[0].get('setId', 0) if raws else 0
        meta = self.raw.setdefault(META_KEY, {})
        added = []
        for item in items:
            notes = list(item.warnings)
            names = []
            for wanted in [item.name, *item.aliases]:
                name, n = wanted, 1
                while name in taken or name in names:
                    n += 1
                    name = f'{wanted}-{n}'
                if name != wanted:
                    notes.append(f'ชื่อ "{wanted}" ซ้ำ ใช้ "{name}" แทน')
                names.append(name)
            if keep_codes and item.code is not None and item.code not in codes:
                code = item.code
            else:
                code = self.next_code()
                if keep_codes and item.code is not None:
                    notes.append(f'codepoint {item.code:#x} ซ้ำ ใช้ {code:#x} แทน')
            if is_pua(code):
                meta['lastCode'] = max(meta.get('lastCode', 0), code)
            codes.add(code)
            taken.update(names)

            entry = {
                'icon': {'paths': item.paths, 'attrs': [{} for _ in item.paths],
                         'isMulticolor': False, 'isMulticolor2': False,
                         'grid': item.grid, 'tags': item.tags or [names[0]]},
                'attrs': [{} for _ in item.paths],
                'properties': {'order': next_order, 'id': next_id, 'name': ', '.join(names),
                               'prevSize': 32, 'code': code},
                'setIdx': 0, 'setId': set_id, 'iconIdx': len(raws),
            }
            if abs(item.width - self.height) > 1e-6:
                entry['icon']['width'] = item.width
            if item.source:
                entry[META_KEY] = {'source': item.source}
            raws.append(entry)
            next_id += 1
            next_order += 1
            added.append((Icon(entry, self.height), notes))
        return added

    def validate(self) -> list[str]:
        """ปัญหาที่ทำให้ build ไม่ได้หรือได้ฟอนต์ผิด — ว่าง = ใช้ได้"""
        issues = []
        codes = collections.Counter()
        names = collections.Counter()
        for i, icon in enumerate(self.icons):
            label = icon.name or f'#{i}'
            try:
                code = icon.code
            except (KeyError, TypeError, ValueError):
                issues.append(f'{label}: ไม่มี codepoint')
                continue
            codes[code] += 1
            if not 0 < code <= MAX_CODE:
                issues.append(f'{label}: codepoint {code:#x} อยู่นอกช่วง Unicode')
            if not icon.names:
                issues.append(f'#{i} ({code:#x}): ไม่มีชื่อคลาส')
            for name in icon.names:
                names[name] += 1
                if not CLASS_NAME.match(name):
                    issues.append(f'{label}: ชื่อคลาส "{name}" ใช้ได้แค่ A-Z a-z 0-9 _ -')
            if not icon.paths:
                issues.append(f'{label}: ไม่มีเส้น (paths ว่าง)')
            if icon.multicolor:
                issues.append(f'{label}: ไอคอนหลายสีใส่ในฟอนต์ไม่ได้ (ฟอนต์เป็นสีเดียว)')
        issues += [f'codepoint {c:#x} ซ้ำ {n} ไอคอน' for c, n in codes.items() if n > 1]
        issues += [f'ชื่อคลาส "{n}" ซ้ำ {c} ไอคอน' for n, c in names.items() if c > 1]
        return issues
