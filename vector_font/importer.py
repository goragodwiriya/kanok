"""นำเข้าไอคอนจากไฟล์ภายนอก — ผลเป็น path SVG ในพิกัดไอคอน (สูง height หน่วย แกน y ชี้ลง)

แหล่งที่รับ:
- SVG ไฟล์เดียว, โฟลเดอร์ (ค้นทุกชั้น), zip ที่มี SVG
- ฟอนต์ไอคอน .ttf .otf .woff .woff2 (ชื่อไอคอนอ่านจาก CSS ที่มากับฟอนต์ได้)
- selection.json ของ IcoMoon ชุดอื่น

SVG ทุกไฟล์ผ่าน picosvg: shape → path, ใส่ transform ลงพิกัด, เส้น (stroke) → รูปทึบ, evenodd → nonzero
แล้วรวมเป็นรูปสีเดียวตามลำดับการวาด: รูปสีขาวลบออก (เจาะรู) สีอื่นรวมเข้า
ไฟล์ที่นำเข้าเป็นข้อมูลภายนอก — picosvg ปิดการอ่าน entity ภายนอกแล้ว และจำกัดขนาดไฟล์ไว้
"""
from __future__ import annotations

import re
import statistics
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import pathops
from fontTools.pens.areaPen import AreaPen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont
from picosvg.svg import SVG

from . import css
from .project import Project, fmt

MAX_SVG_BYTES = 5 * 1024 * 1024
MAX_ZIP_MEMBERS = 5000
FONT_SUFFIXES = {'.ttf', '.otf', '.woff', '.woff2'}
WHITE = {'white', '#fff', '#ffffff', 'rgb(255,255,255)'}
_UNSUPPORTED = re.compile(r'<(text|image|foreignObject|filter|mask|pattern)\b')
_PATH_DATA = re.compile(r'^[MmZzLlHhVvCcSsQqTtAa0-9eE.,+\-\s]*$')
_GENERIC_GLYPH = re.compile(r'^(\.notdef|uni[0-9A-Fa-f]{4,6}|u[0-9A-Fa-f]{4,6}|glyph\d*|g\d+|cid\d+)$')


@dataclass
class Imported:
    name: str                       # ชื่อที่เสนอ (ปรับให้ไม่ซ้ำตอนเพิ่มเข้าโปรเจ็ค)
    paths: list[str]                # path SVG ในพิกัดไอคอน
    width: float
    code: int | None = None         # codepoint จากต้นทาง (ฟอนต์/selection.json)
    grid: int = 0
    tags: list[str] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    source: str = ''
    warnings: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    icons: list[Imported] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)     # แหล่งที่นำเข้าไม่ได้
    notes: list[str] = field(default_factory=list)      # ข้อมูลประกอบ เช่น กรอบที่ใช้กับฟอนต์


def is_control(code: int) -> bool:
    return code < 0x20 or 0x7F <= code <= 0x9F


def slug(text: str) -> str:
    """ทำเป็นชื่อคลาสที่ใช้ได้ (a-z 0-9 _ -)"""
    s = re.sub(r'[^a-z0-9_-]+', '-', text.strip().lower()).strip('-')
    return re.sub(r'-{2,}', '-', s)


def _svg_d(draw) -> str:
    pen = SVGPathPen(None, ntos=fmt)
    draw(pen)
    return pen.getCommands()


# ---------------------------------------------------------------- SVG

def svg_to_icon(text: str | bytes, name: str, height: float = 1024, source: str = '') -> Imported:
    """แปลง SVG หนึ่งไฟล์เป็นไอคอนสีเดียว — ย่อขยายให้ความสูง viewBox เท่ากับ height"""
    if isinstance(text, bytes):
        if len(text) > MAX_SVG_BYTES:
            raise ValueError('ไฟล์ใหญ่เกิน 5 MB')
        text = text.decode('utf-8-sig')
    warnings = [f'ตัด <{tag}> ทิ้ง (ใส่ในฟอนต์ไม่ได้)' for tag in sorted(set(_UNSUPPORTED.findall(text)))]
    try:
        pico = SVG.fromstring(text).topicosvg(drop_unsupported=True)
    except Exception as e:      # picosvg/lxml โยนได้หลายแบบเมื่อไฟล์ผิดรูป
        raise ValueError(f'อ่าน SVG ไม่ได้: {e}') from e
    box = pico.view_box() or pico.bounding_box()
    if box is None or box.h <= 0 or box.w <= 0:
        raise ValueError('ไม่มี viewBox และหาขนาดรูปไม่ได้')
    scale = height / box.h

    result = pathops.Path()
    colors, translucent = set(), False
    for shape in pico.shapes():
        fill = str(shape.fill).strip().lower().replace(' ', '')
        alpha = float(shape.opacity) * float(shape.fill_opacity)
        if fill == 'none' or alpha <= 0:
            continue
        path = pathops.Path()
        parse_path(shape.d, TransformPen(path.getPen(), (scale, 0, 0, scale, -box.x * scale, -box.y * scale)))
        if fill in WHITE:
            result = pathops.op(result, path, pathops.PathOp.DIFFERENCE)
        else:
            result = pathops.op(result, path, pathops.PathOp.UNION)
            colors.add(fill)
            translucent |= alpha < 1
    if len(colors) > 1:
        warnings.append(f'มี {len(colors)} สี รวมเป็นสีเดียว')
    if translucent:
        warnings.append('มีส่วนโปร่งแสง รวมเป็นสีทึบ')

    d = _svg_d(result.draw)
    if not d or abs(result.area) < 1:
        raise ValueError('ไม่มีรูปที่วาดได้')
    return Imported(name=slug(name) or 'icon', paths=[d], width=round(box.w * scale, 3),
                    tags=[slug(name)] if slug(name) else [], source=source, warnings=warnings)


def import_svg_file(path: Path, height: float) -> Imported:
    if path.stat().st_size > MAX_SVG_BYTES:
        raise ValueError('ไฟล์ใหญ่เกิน 5 MB')
    return svg_to_icon(path.read_bytes(), path.stem, height, str(path))


def import_zip(path: Path, height: float, result: ImportResult) -> None:
    """อ่าน SVG จาก zip ในหน่วยความจำ ไม่แตกไฟล์ลงดิสก์"""
    with zipfile.ZipFile(path) as zf:
        members = [m for m in zf.infolist() if m.filename.lower().endswith('.svg')
                   and not m.is_dir() and '__MACOSX' not in m.filename]
        if len(members) > MAX_ZIP_MEMBERS:
            raise ValueError(f'มี SVG {len(members)} ไฟล์ เกิน {MAX_ZIP_MEMBERS}')
        for m in sorted(members, key=lambda m: m.filename):
            label = f'{path}:{m.filename}'
            if m.file_size > MAX_SVG_BYTES:
                result.errors.append(f'{label}: ไฟล์ใหญ่เกิน 5 MB')
                continue
            try:
                result.icons.append(svg_to_icon(zf.read(m), PurePosixPath(m.filename).stem, height, label))
            except ValueError as e:
                result.errors.append(f'{label}: {e}')


# ---------------------------------------------------------------- ฟอนต์

def names_from_css(text: str) -> dict[int, list[str]]:
    """อ่านชื่อไอคอนจาก CSS ที่มากับฟอนต์ เช่น .glyphicon-asterisk:before { content: "\\2a" }

    ตัดคำนำหน้าที่ทุกคลาสใช้ร่วมกัน (glyphicon-, fa-, icon-) ออก — คืน {codepoint: [ชื่อ, ชื่อเรียกแทน...]}
    """
    pairs = []
    for rule in css.parse(text):
        if rule.code is None:
            continue
        for sel in rule.selectors:
            m = re.fullmatch(r'\.([\w-]+)::?before', sel)
            if m:
                pairs.append((rule.code, m.group(1)))
    heads = [n.split('-', 1)[0] + '-' for _, n in pairs if '-' in n]
    prefix = statistics.mode(heads) if heads else ''
    if prefix and sum(1 for h in heads if h == prefix) < len(pairs) * 0.8:
        prefix = ''
    names: dict[int, list[str]] = {}
    for code, n in pairs:
        n = n[len(prefix):] if prefix and n.startswith(prefix) else n
        if n not in names.setdefault(code, []):
            names[code].append(n)
    return names


def _font_box(font: TTFont, glyphs: list[tuple[int, str]]) -> tuple[float, str]:
    """ค่า ascent ของกรอบ em ที่ใช้วางไอคอน (font unit) และคำอธิบายว่าได้มาอย่างไร

    ใช้ระยะในฟอนต์ (OS/2 typo หรือ hhea ที่รวมกันเท่ากับ em) ถ้ารูปส่วนใหญ่อยู่ในกรอบนั้น
    ไม่อย่างนั้นวางกรอบให้ครอบกลางรูปจริง — บางฟอนต์ (เช่น GLYPHICONS) ระยะในฟอนต์ไม่ตรงกับที่วาดไว้
    """
    upm = font['head'].unitsPerEm
    ascent, how = None, ''
    os2 = font['OS/2'] if 'OS/2' in font else None
    if os2 is not None and os2.sTypoAscender - os2.sTypoDescender == upm:
        ascent, how = os2.sTypoAscender, 'OS/2 typo'
    elif font['hhea'].ascent - font['hhea'].descent == upm:
        ascent, how = font['hhea'].ascent, 'hhea'
    else:
        hhea = font['hhea']
        ascent = upm * hhea.ascent / (hhea.ascent - hhea.descent)
        how = 'hhea ตามสัดส่วน'

    gs = font.getGlyphSet()
    lows, highs = [], []
    for _, gname in glyphs:
        bp = BoundsPen(gs)
        gs[gname].draw(bp)
        if bp.bounds:
            lows.append(bp.bounds[1])
            highs.append(bp.bounds[3])
    if lows:
        low, high = statistics.median(lows), statistics.median(highs)
        tol = upm * 0.02
        if low < ascent - upm - tol or high > ascent + tol:
            ascent = (low + high) / 2 + upm / 2
            how = f'กลางรูปจริง (ระยะใน{how}ไม่ตรงกับรูป)'
    return ascent, how


def import_font(path: Path, height: float, names: dict[int, list[str]] | None = None,
                ascent: float | None = None) -> tuple[list[Imported], str]:
    font = TTFont(str(path))
    upm = font['head'].unitsPerEm
    gs = font.getGlyphSet()
    cmap = sorted(font.getBestCmap().items())
    # อักขระควบคุมใช้เป็นไอคอนไม่ได้ (IcoMoon ใส่รูปไว้ที่ U+0000, U+0001 ให้ IE รุ่นเก่า)
    glyphs = [(c, g) for c, g in cmap if not is_control(c)]
    if ascent is None:
        ascent, how = _font_box(font, glyphs)
    else:
        how = 'กำหนดเอง'
    note = f'{path.name}: em {upm}, กรอบ ascent {fmt(ascent)} ({how})'
    if len(glyphs) < len(cmap):
        note += f', ข้ามอักขระควบคุม {len(cmap) - len(glyphs)} ตัว'
    scale = height / upm

    icons = []
    for code, gname in glyphs:
        rec = DecomposingRecordingPen(gs)
        gs[gname].draw(rec)
        area = AreaPen()
        rec.replay(area)
        if abs(area.value) < 1:
            continue        # ช่องว่าง หรือ contour ที่ไม่มีพื้นที่ (IcoMoon ใส่จุดเดียวไว้ที่ช่องว่าง)
        d = _svg_d(lambda pen: rec.replay(TransformPen(pen, (scale, 0, 0, -scale, 0, ascent * scale))))
        given = (names or {}).get(code, [])
        if given:
            name, aliases = given[0], given[1:]
        elif not _GENERIC_GLYPH.match(gname):
            name, aliases = gname, []
        else:
            name, aliases = f'u{code:x}', []
        icons.append(Imported(name=slug(name) or f'u{code:x}', paths=[d],
                              width=round(font['hmtx'][gname][0] * scale, 3), code=code,
                              tags=[slug(name)], aliases=[slug(a) for a in aliases if slug(a)],
                              source=f'{path}#{gname}'))
    return icons, note


# ---------------------------------------------------------------- selection.json

def import_selection(path: Path, height: float) -> list[Imported]:
    other = Project.load(path)
    scale = height / other.height
    icons = []
    for icon in other.icons:
        if not all(_PATH_DATA.match(d) for d in icon.paths):
            raise ValueError(f'ไอคอน "{icon.name}" มีอักขระที่ไม่ใช่ path data')
        if scale == 1:
            paths = icon.paths
        else:
            paths = [_svg_d(lambda pen, d=d: parse_path(d, TransformPen(pen, (scale, 0, 0, scale, 0, 0))))
                     for d in icon.paths]
        names = icon.names
        icons.append(Imported(name=names[0] if names else f'u{icon.code:x}', paths=paths,
                              width=round(icon.width * scale, 3), code=icon.code, grid=icon.grid,
                              tags=icon.tags, aliases=names[1:], source=f'{path}#{icon.name}'))
    return icons


# ---------------------------------------------------------------- รวม

def import_sources(sources: list[str | Path], height: float = 1024,
                   names_css: list[str | Path] = (), ascent: float | None = None) -> ImportResult:
    names: dict[int, list[str]] = {}
    for path in names_css:
        for code, n in names_from_css(Path(path).read_text(encoding='utf-8')).items():
            names.setdefault(code, []).extend(x for x in n if x not in names.get(code, []))

    result = ImportResult()
    for src in sources:
        path = Path(src)
        try:
            if path.is_dir():
                for f in sorted(p for p in path.rglob('*') if p.suffix.lower() == '.svg' and p.is_file()):
                    try:
                        result.icons.append(import_svg_file(f, height))
                    except ValueError as e:
                        result.errors.append(f'{f}: {e}')
            elif path.suffix.lower() == '.svg':
                result.icons.append(import_svg_file(path, height))
            elif path.suffix.lower() == '.zip':
                import_zip(path, height, result)
            elif path.suffix.lower() in FONT_SUFFIXES:
                icons, note = import_font(path, height, names, ascent)
                result.icons += icons
                result.notes.append(note)
            elif path.suffix.lower() == '.json':
                result.icons += import_selection(path, height)
            else:
                result.errors.append(f'{path}: ไม่รู้จักชนิดไฟล์')
        except (OSError, ValueError, zipfile.BadZipFile) as e:
            result.errors.append(f'{path}: {e}')
        except Exception as e:      # ฟอนต์เสีย/ไม่ใช่ฟอนต์ — fontTools โยนได้หลายแบบ
            result.errors.append(f'{path}: อ่านไม่ได้ ({type(e).__name__}: {e})')
    return result
