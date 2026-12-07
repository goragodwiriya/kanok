"""ทดสอบการนำเข้า — ต้องมี picosvg/skia-pathops (รันด้วย venv ของ install.sh)"""
from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from fontTools.ttLib import TTFont

from vector_font import build, preview
from vector_font.project import FIRST_CODE, Project

try:
    import pathops
    from fontTools.svgLib.path import parse_path

    from vector_font import importer
except ImportError:     # python ของระบบที่ไม่มี picosvg
    importer = None

from tests.test_engine import HAS_NOWJS, NOWJS_CSS

GLYPHICONS = Path('/usr/share/fonts/truetype/glyphicons/glyphicons-halflings-regular.ttf')

LUCIDE_HOME = ('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" '
               'stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
               '<path d="M3 9l9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
               '<polyline points="9 22 9 12 15 12 15 22"/></svg>')
DIAMOND_HOLE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                '<g transform="translate(16 16) rotate(45)"><rect x="-8" y="-8" width="16" height="16"/></g>'
                '<circle cx="16" cy="16" r="4" fill="white"/></svg>')
EVENODD = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"><path fill-rule="evenodd" d="M0 0h16v16H0zM4 4h8v8H4z"/></svg>'
WIDE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 512"><rect y="64" width="640" height="384" fill="#e33"/>'
        '<rect x="64" y="128" width="200" height="256" fill="#33e" opacity=".5"/><text x="300" y="300">Hi</text></svg>')


def shape(icon) -> 'pathops.Path':
    path = pathops.Path()
    for d in icon.paths:
        parse_path(d, path.getPen())
    return path


@unittest.skipIf(importer is None, 'ไม่มี picosvg/skia-pathops')
class SvgImportTest(unittest.TestCase):
    def test_stroke_becomes_outline(self):
        icon = importer.svg_to_icon(LUCIDE_HOME, 'Home')
        self.assertEqual((icon.name, icon.width), ('home', 1024))
        p = shape(icon)
        self.assertTrue(p.contains((128, 640)))      # ผนังซ้าย (เส้นที่ x=3 ของ 24)
        self.assertFalse(p.contains((256, 512)))     # ในบ้าน — ต้องโล่ง
        self.assertEqual(icon.warnings, [])

    def test_white_shape_cuts_hole(self):
        p = shape(importer.svg_to_icon(DIAMOND_HOLE, 'd'))
        self.assertTrue(p.contains((512, 300)))
        self.assertFalse(p.contains((512, 512)))

    def test_evenodd_hole(self):
        p = shape(importer.svg_to_icon(EVENODD, 'frame'))
        self.assertTrue(p.contains((64, 64)))
        self.assertFalse(p.contains((512, 512)))

    def test_wide_and_warnings(self):
        icon = importer.svg_to_icon(WIDE, 'Wide Logo')
        self.assertEqual((icon.name, icon.width), ('wide-logo', 1280))
        joined = ' '.join(icon.warnings)
        for word in ('<text>', '2 สี', 'โปร่งแสง'):
            self.assertIn(word, joined)

    def test_rejects_bad_input(self):
        for text in ('not svg', '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9">'
                                '<rect width="9" height="9" fill="white"/></svg>'):
            with self.assertRaises(ValueError):
                importer.svg_to_icon(text, 'x')

    def test_external_entity_not_resolved(self):
        with tempfile.TemporaryDirectory() as tmp:
            secret = Path(tmp) / 'secret.txt'
            secret.write_text('M0 0h9v9H0z')
            text = (f'<!DOCTYPE svg [<!ENTITY x SYSTEM "{secret.as_uri()}">]>'
                    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><path d="&x;"/></svg>')
            try:
                icon = importer.svg_to_icon(text, 'x')
            except ValueError:
                return
            self.assertNotIn('1024', icon.paths[0])  # ถ้าอ่าน entity จะได้สี่เหลี่ยมเต็มกรอบ


@unittest.skipIf(importer is None, 'ไม่มี picosvg/skia-pathops')
class SourcesTest(unittest.TestCase):
    def test_folder_zip_and_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'icons' / 'sub').mkdir(parents=True)
            (root / 'icons' / 'a.svg').write_text(EVENODD)
            (root / 'icons' / 'sub' / 'b.svg').write_text(DIAMOND_HOLE)
            (root / 'icons' / 'broken.svg').write_text('oops')
            with zipfile.ZipFile(root / 'pack.zip', 'w') as zf:
                zf.writestr('pack/c.svg', LUCIDE_HOME)
                zf.writestr('__MACOSX/pack/._c.svg', 'junk')
                zf.writestr('readme.txt', 'x')
            result = importer.import_sources([root / 'icons', root / 'pack.zip', root / 'x.png'])
        self.assertEqual([i.name for i in result.icons], ['a', 'b', 'c'])
        self.assertEqual(len(result.errors), 2)      # broken.svg + ชนิดไฟล์ .png

    def test_names_from_css(self):
        names = importer.names_from_css(
            '.glyphicon-asterisk:before{content:"\\2a"}.glyphicon-eur:before,.glyphicon-euro:before'
            '{content:"\\20ac"}.glyphicon-plus:before{content:"\\002b"}')
        self.assertEqual(names, {0x2A: ['asterisk'], 0x20AC: ['eur', 'euro'], 0x2B: ['plus']})

    def test_selection_scaled_and_validated(self):
        other = Project.new('other')
        other.raw['height'] = 512
        other.raw['icons'].append({'icon': {'paths': ['M0 0h512v512H0z'], 'width': 256, 'grid': 16, 'tags': []},
                                   'properties': {'name': 'sq, square', 'code': 0xE900}})
        with tempfile.TemporaryDirectory() as tmp:
            path = other.save(Path(tmp) / 'other.json')
            icon, = importer.import_selection(path, 1024)
            self.assertEqual((icon.width, icon.aliases, icon.grid), (512, ['square'], 16))
            self.assertIn('1024', icon.paths[0])
            other.raw['icons'][0]['icon']['paths'] = ['M0 0"/><script>alert(1)</script>']
            other.save(path)
            with self.assertRaises(ValueError):
                importer.import_selection(path, 1024)


class AddIconsTest(unittest.TestCase):
    def item(self, name, code=None, aliases=()):
        from dataclasses import make_dataclass    # ไม่ต้องพึ่ง importer (picosvg) ในชุดนี้
        Item = make_dataclass('Item', ['name', 'paths', 'width', 'code', 'grid', 'tags', 'aliases', 'source', 'warnings'])
        return Item(name, ['M0 0h1024v1024H0z'], 1024, code, 0, [], list(aliases), 'test', [])

    def test_codes_never_reused(self):
        p = Project.new('t')
        p.add_icons([self.item('a'), self.item('b')])
        self.assertEqual([i.code for i in p.icons], [FIRST_CODE, FIRST_CODE + 1])
        p.raw['icons'].pop()                          # ลบตัวท้าย
        p.add_icons([self.item('c')])
        self.assertEqual(p.icons[-1].code, FIRST_CODE + 2)

    def test_continues_after_existing_codes(self):
        p = Project.new('t')
        p.add_icons([self.item('a', 0xF245), self.item('q', 0x22)], keep_codes=True)
        p.add_icons([self.item('b')])
        self.assertEqual([i.code for i in p.icons], [0xF245, 0x22, 0xF246])

    def test_names_and_codes_deduplicated(self):
        p = Project.new('t')
        p.add_icons([self.item('a', 0xE900)], keep_codes=True)
        added = p.add_icons([self.item('a', 0xE900, aliases=['a'])], keep_codes=True)
        icon, notes = added[0]
        self.assertEqual(icon.names, ['a-2', 'a-3'])
        self.assertEqual(icon.code, 0xE901)
        self.assertEqual(len(notes), 3)
        self.assertEqual(p.validate(), [])

    def test_new_project_builds(self):
        p = Project.new('demo-icons', 'di-')
        p.add_icons([self.item('box')])
        result = build.build(p)
        self.assertIn('.di-box:before', result.css)
        self.assertEqual(TTFont(io.BytesIO(result.ttf)).getBestCmap().keys(), {FIRST_CODE})

    def test_preview_escapes(self):
        p = Project.new('t')
        p.add_icons([self.item('a')])
        p.raw['icons'][0]['icon']['paths'] = ['M0 0"/><script>x</script>']
        page = preview.render(p)
        self.assertNotIn('<script>', page)


@unittest.skipUnless(importer is not None and HAS_NOWJS, 'ไม่มี picosvg หรือ icomoon ของ Now.js')
class FontImportRoundTripTest(unittest.TestCase):
    def test_icomoon_font_round_trip(self):
        """นำเข้า icomoon.ttf ทั้งชุด แล้ว build ต้องได้ฟอนต์ที่รูปเหมือนเดิม"""
        from vector_font.verify import verify
        ref = NOWJS_CSS / 'fonts' / 'icomoon.ttf'
        p = Project.new('icomoon')
        result = importer.import_sources([ref])
        self.assertEqual(result.errors, [])
        p.add_icons(result.icons, keep_codes=True)
        self.assertEqual(len(p.icons), 296)          # ไม่รวม U+0000, U+0001, ช่องว่าง
        report = verify(p, build.build(p).ttf, ref)
        self.assertTrue(report.ok, report.render())


@unittest.skipUnless(importer is not None and GLYPHICONS.is_file(), 'ไม่มี GLYPHICONS')
class GlyphiconsImportTest(unittest.TestCase):
    def test_box_from_glyphs(self):
        """ระยะในฟอนต์ไม่ตรงกับรูป — ต้องวางกรอบให้ครอบรูปจริง"""
        icons, note = importer.import_font(GLYPHICONS, 1024)
        self.assertIn('กลางรูปจริง', note)
        self.assertGreater(len(icons), 200)
        star = next(i for i in icons if i.code == 0xE006)
        x0, y0, x1, y1 = shape(star).bounds
        self.assertGreaterEqual(y0, -20)
        self.assertLessEqual(y1, 1044)


if __name__ == '__main__':
    unittest.main()
