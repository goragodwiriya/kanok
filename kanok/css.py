"""สร้างและอ่าน CSS ของฟอนต์ไอคอน

ไฟล์ที่สร้างมีแค่ @font-face กับกฎ .<prefix><ชื่อ>:before { content } เท่านั้น
สไตล์ร่วม, selector อื่นที่ใช้ codepoint ของฟอนต์ และไอคอนที่เป็นตัวอักษร ต้องอยู่ในไฟล์ที่เขียนมือแยกต่างหาก
ไฟล์ที่สร้างจึง build ทับได้ทุกครั้งโดยไม่มีอะไรหาย
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .project import Project

_COMMENT = re.compile(r'/\*.*?\*/', re.S)
_AT_STATEMENT = re.compile(r'@(?:import|charset|namespace)[^;{]*;')
_RULE = re.compile(r'([^{}]+)\{([^{}]*)\}')
_CONTENT = re.compile(r'content\s*:\s*(["\'])(.*?)\1', re.S)
_HEX_ONLY = re.compile(r'\\([0-9a-fA-F]{1,6})\s?')
_PUA_ESCAPE = re.compile(r'content\s*:\s*["\']\\([0-9a-fA-F]{4,6})["\']')


def escape(code: int) -> str:
    return f'\\{code:x}'


def generate(project: Project, version: str, font_url: str = 'fonts/', header: bool = True) -> str:
    family = project.family
    stem = re.sub(r'[^A-Za-z0-9_-]', '', family) or 'icons'
    lines = [
        '/* สร้างโดย Kanok จาก selection.json — ห้ามแก้ไฟล์นี้ด้วยมือ build ใหม่จะเขียนทับ',
        '   กฎที่เขียนมือ (สไตล์ร่วม, selector อื่น, ไอคอนตัวอักษร) ให้อยู่ในไฟล์อื่น */',
    ] if header else []
    lines += [
        '@font-face {',
        f"  font-family: '{family}';",
        f"  src: url('{font_url}{stem}.woff2?{version}') format('woff2');",
        '  font-weight: normal;',
        '  font-style: normal;',
        '  font-display: swap;',
        '}',
    ]
    for icon in project.icons:
        selectors = ',\n'.join(f'.{project.prefix}{name}:before' for name in icon.names)
        lines += [f'{selectors} {{', f'  content: "{escape(icon.code)}";', '}']
    return '\n'.join(lines) + '\n'


def markers(project: Project, tool: str = 'kanok') -> tuple[str, str]:
    return f'/* BEGIN {tool} {project.family} */', f'/* END {tool} {project.family} */'


LEGACY_TOOLS = ('vector-font',)     # ชื่อเดิมของโปรแกรม — ไฟล์ที่ deploy ไว้ก่อนเปลี่ยนชื่อยังใช้ได้


def block(project: Project, version: str, font_url: str = 'fonts/') -> str:
    """ส่วนที่โปรแกรมเขียนใน CSS ของโปรเจ็ค — อยู่ระหว่าง BEGIN/END เท่านั้น นอกช่วงเป็นของที่เขียนมือ"""
    begin, end = markers(project)
    return f'{begin}\n{generate(project, version, font_url, header=False)}{end}'


def replace_block(text: str, project: Project, version: str, font_url: str = 'fonts/') -> str:
    """แทนเฉพาะช่วง BEGIN/END — ไม่พบช่วงนี้ไม่แก้อะไร (ต้องใส่ตัวกั้นในไฟล์เองครั้งแรก)"""
    for tool in ('kanok', *LEGACY_TOOLS):
        begin, end = markers(project, tool)
        start, stop = text.find(begin), text.find(end)
        if start >= 0 and stop > start and text.count(begin) == 1 and text.count(end) == 1:
            return text[:start] + block(project, version, font_url) + text[stop + len(end):]
    begin, end = markers(project)
    raise ValueError(f'ไม่พบช่วง {begin} … {end} ใน CSS (ต้องมีอย่างละหนึ่งครั้ง) — '
                     'ใส่ตัวกั้นครอบกฎไอคอนที่สร้างอัตโนมัติก่อน')


@dataclass
class Rule:
    selectors: list[str]
    content: str | None      # ข้อความใน content: "..." ตามที่เขียน (ยังไม่ถอด escape)

    @property
    def code(self) -> int | None:
        """codepoint เมื่อ content เป็น escape ตัวเดียว เช่น "\\e909" — อย่างอื่นเป็น None"""
        if self.content is None:
            return None
        m = _HEX_ONLY.fullmatch(self.content)
        return int(m.group(1), 16) if m else None


def parse(text: str) -> list[Rule]:
    """อ่าน CSS แบบเรียบ (ไม่มี @media ซ้อน) — พอสำหรับไฟล์ฟอนต์ไอคอน"""
    text = _AT_STATEMENT.sub('', _COMMENT.sub('', text))
    rules = []
    for selector_text, body in _RULE.findall(text):
        m = _CONTENT.search(body)
        selectors = [s.strip() for s in selector_text.split(',') if s.strip()]
        rules.append(Rule(selectors, m.group(2) if m else None))
    return rules


def class_of(selector: str, prefix: str) -> str | None:
    """ชื่อไอคอนจาก selector แบบ .<prefix>ชื่อ:before — selector แบบอื่นคืน None"""
    m = re.fullmatch(re.escape('.' + prefix) + r'([\w-]+)::?before', selector)
    return m.group(1) if m else None


def pua_codes(text: str) -> set[int]:
    """codepoint ในช่วง Private Use Area ที่ CSS อ้างตรง ๆ ใน content"""
    codes = {int(h, 16) for h in _PUA_ESCAPE.findall(_COMMENT.sub('', text))}
    return {c for c in codes if 0xE000 <= c <= 0xF8FF or 0xF0000 <= c <= 0x10FFFD}
