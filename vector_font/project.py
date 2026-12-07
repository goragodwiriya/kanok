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
import re
from dataclasses import dataclass
from pathlib import Path

CLASS_NAME = re.compile(r'^[A-Za-z0-9_-]+$')
MAX_CODE = 0x10FFFF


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

    def save(self, path: str | Path | None = None) -> Path:
        """บันทึกแบบ JSON บรรทัดเดียวเหมือนที่ IcoMoon เขียน"""
        path = Path(path or self.path)
        path.write_text(json.dumps(self.raw, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
        return path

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
