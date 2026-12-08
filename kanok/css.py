"""สร้างและอ่าน CSS ของฟอนต์ไอคอน

ไฟล์ที่สร้างเป็นแบบเดียวกับ style.css ของ IcoMoon: @font-face, กฎพื้นฐานของคลาส <prefix>*
และกฎ .<prefix><ชื่อ>:before { content } — มีเฉพาะสิ่งที่มาจาก selection.json จึงเขียนทับได้ทุกครั้งโดยไม่มีอะไรหาย
การจัดวาง, selector อื่นที่ใช้ codepoint ของฟอนต์ และไอคอนที่เป็นตัวอักษร ต้องอยู่ในไฟล์ที่เขียนมือแยกต่างหาก

ไฟล์ปลายทางมีสองแบบ (ดู render_file):
- ทั้งไฟล์เป็นของโปรแกรม — ขึ้นต้นด้วยหัว HEADER
- ไฟล์ที่มีกฎเขียนมือปนอยู่ — โปรแกรมแทนเฉพาะช่วง /* BEGIN kanok <ชื่อ> */ … /* END kanok <ชื่อ> */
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


HEADER = '/* สร้างโดย Kanok'      # บรรทัดแรกของไฟล์ที่โปรแกรมเป็นเจ้าของทั้งไฟล์


def base_rule(project: Project) -> list[str]:
    """สไตล์ร่วมของทุกไอคอน (แบบ IcoMoon) แต่ใส่ที่ :before เพื่อไม่ให้ข้อความในแท็กเดียวกันเปลี่ยนฟอนต์

    :where() ทำให้ specificity เป็น 0 — กฎที่เขียนมือ เช่น ไอคอนตัวอักษร .icon-bold:before { font-family: Arial !important }
    ชนะได้เสมอโดยไม่ขึ้นกับลำดับการโหลดไฟล์
    """
    p = project.prefix
    return [
        f':where([class^="{p}"], [class*=" {p}"]):before {{',
        f"  font-family: '{project.family}' !important;",
        '  speak: never;',
        '  font-style: normal;',
        '  font-weight: normal;',
        '  font-variant: normal;',
        '  text-transform: none;',
        '  line-height: 1;',
        '  -webkit-font-smoothing: antialiased;',
        '  -moz-osx-font-smoothing: grayscale;',
        '}',
    ]


def generate(project: Project, version: str, font_url: str = 'fonts/', header: bool = True,
             font_src: str | None = None) -> str:
    """font_src: URL ของฟอนต์ที่ใช้แทน <font_url><ชื่อ>.woff2?<version> (หน้าตัวอย่างใช้ data: URI)"""
    family = project.family
    stem = re.sub(r'[^A-Za-z0-9_-]', '', family) or 'icons'
    src = font_src or f'{font_url}{stem}.woff2?{version}'
    lines = [
        f'{HEADER} จาก selection.json — ห้ามแก้ด้วยมือ deploy ครั้งต่อไปจะเขียนทับทั้งไฟล์',
        '   การจัดวาง, selector อื่นที่ใช้รูปในฟอนต์ และไอคอนตัวอักษร ให้เขียนในไฟล์อื่น */',
    ] if header else []
    lines += [
        '@font-face {',
        f"  font-family: '{family}';",
        f"  src: url('{src}') format('woff2');",
        '  font-weight: normal;',
        '  font-style: normal;',
        '  font-display: swap;',
        '}',
    ]
    lines += base_rule(project)
    for icon in project.icons:
        selectors = ',\n'.join(f'.{project.prefix}{name}:before' for name in icon.names)
        lines += [f'{selectors} {{', f'  content: "{escape(icon.code)}";', '}']
    return '\n'.join(lines) + '\n'


def is_generated(text: str) -> bool:
    """ไฟล์ทั้งไฟล์เป็นของโปรแกรม (ขึ้นต้นด้วย HEADER)"""
    return text.lstrip('\ufeff \t\r\n').startswith(HEADER)


def markers(project: Project, tool: str = 'kanok') -> tuple[str, str]:
    return f'/* BEGIN {tool} {project.family} */', f'/* END {tool} {project.family} */'


LEGACY_TOOLS = ('vector-font',)     # ชื่อเดิมของโปรแกรม — ไฟล์ที่ deploy ไว้ก่อนเปลี่ยนชื่อยังใช้ได้


def block(project: Project, version: str, font_url: str = 'fonts/') -> str:
    """ส่วนที่โปรแกรมเขียนใน CSS ของโปรเจ็ค — อยู่ระหว่าง BEGIN/END เท่านั้น นอกช่วงเป็นของที่เขียนมือ"""
    begin, end = markers(project)
    return f'{begin}\n{generate(project, version, font_url, header=False)}{end}'


def _find_block(text: str, project: Project) -> tuple[int, int] | None:
    """ตำแหน่ง (ต้น, ท้าย) ของช่วง BEGIN/END — ต้องมีอย่างละหนึ่งครั้ง ไม่อย่างนั้น None"""
    for tool in ('kanok', *LEGACY_TOOLS):
        begin, end = markers(project, tool)
        start, stop = text.find(begin), text.find(end)
        if start >= 0 and stop > start and text.count(begin) == 1 and text.count(end) == 1:
            return start, stop + len(end)
    return None


def _no_block(project: Project) -> ValueError:
    begin, end = markers(project)
    return ValueError(f'ไม่พบช่วง {begin} … {end} ใน CSS (ต้องมีอย่างละหนึ่งครั้ง) — '
                      'ใส่ตัวกั้นครอบกฎไอคอนที่สร้างอัตโนมัติก่อน หรือย้ายกฎที่เขียนมือออกให้โปรแกรมเขียนทั้งไฟล์')


def replace_block(text: str, project: Project, version: str, font_url: str = 'fonts/') -> str:
    """แทนเฉพาะช่วง BEGIN/END — ไม่พบช่วงนี้ไม่แก้อะไร (ต้องใส่ตัวกั้นในไฟล์เองครั้งแรก)"""
    span = _find_block(text, project)
    if span is None:
        raise _no_block(project)
    return text[:span[0]] + block(project, version, font_url) + text[span[1]:]


def render_file(text: str | None, project: Project, version: str, font_url: str = 'fonts/') -> str:
    """เนื้อหาใหม่ของ CSS ปลายทาง (text = เนื้อหาเดิม, None = ยังไม่มีไฟล์)

    เขียนทั้งไฟล์เมื่อ: ยังไม่มีไฟล์ · ไฟล์ขึ้นต้นด้วย HEADER · มีช่วง BEGIN/END แต่นอกช่วงมีแค่คอมเมนต์
    (ย้ายกฎที่เขียนมือออกไปแล้ว — deploy ครั้งนั้นจะเปลี่ยนไฟล์เป็นของโปรแกรมทั้งไฟล์)
    มีกฎที่เขียนมือนอกช่วง BEGIN/END → แทนเฉพาะช่วง · ไม่มีทั้งหัวและช่วง → ผิดพลาด ไม่แตะไฟล์
    """
    if text is None or is_generated(text):
        return generate(project, version, font_url)
    span = _find_block(text, project)
    if span is None:
        raise _no_block(project)
    outside = text[:span[0]] + text[span[1]:]
    if not _COMMENT.sub('', outside).strip():
        return generate(project, version, font_url)
    return text[:span[0]] + block(project, version, font_url) + text[span[1]:]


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
