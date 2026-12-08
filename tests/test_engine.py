"""ทดสอบ engine — รัน: python3 -m unittest discover -s tests -t .

ชุด round-trip ใช้ฟอนต์ icomoon ของ Now.js เป็นตัวเทียบ — ชี้โฟลเดอร์ Now/css ด้วยตัวแปร KANOK_NOWJS_CSS
(ต้องมี selection.json, fonts.css และ fonts/icomoon.ttf) ไม่ตั้งตัวแปรนี้ชุดนั้นจะข้าม
"""
from __future__ import annotations

import base64
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont

from kanok import build, css
from kanok.project import Project
from kanok.verify import verify

NOWJS_CSS = Path(os.environ.get('KANOK_NOWJS_CSS') or '/nonexistent')
HAS_NOWJS = (NOWJS_CSS / 'selection.json').is_file() and (NOWJS_CSS / 'fonts' / 'icomoon.ttf').is_file()

SQUARE = 'M0 0h1024v1024h-1024z'


def make_project(icons: list[dict], baseline: float = 6.25) -> Project:
    return Project({
        'IcoMoonType': 'selection',
        'height': 1024,
        'icons': [{'icon': {'paths': [i.get('d', SQUARE)], 'attrs': [{}], 'grid': i.get('grid', 32),
                            **({'width': i['width']} if 'width' in i else {})},
                   'properties': {'name': i['name'], 'code': i['code']}} for i in icons],
        'preferences': {'fontPref': {'prefix': 'icon-', 'metadata': {'fontFamily': 'test'},
                                     'metrics': {'emSize': 1024, 'baseline': baseline}}},
    })


class ProjectTest(unittest.TestCase):
    def test_metrics(self):
        m = make_project([]).metrics
        self.assertEqual((m.em, m.ascent, m.descent, m.scale), (1024, 960, 64, 1.0))

    def test_baseline_shift_matches_icomoon(self):
        p = make_project([])
        self.assertAlmostEqual(p.baseline_shift(32), 0)
        self.assertAlmostEqual(p.baseline_shift(24), 1024 / 48)       # 21.33
        self.assertAlmostEqual(p.baseline_shift(14), 1024 / 14 - 64)  # 9.14
        self.assertAlmostEqual(p.baseline_shift(0), 0)

    def test_names_split_on_comma(self):
        p = make_project([{'name': 'contact, email', 'code': 0xE909}])
        self.assertEqual(p.icons[0].names, ['contact', 'email'])

    def test_validate(self):
        p = make_project([{'name': 'a', 'code': 0xE900}, {'name': 'a', 'code': 0xE900},
                          {'name': 'b c', 'code': 0xE901}])
        issues = '\n'.join(p.validate())
        self.assertIn('codepoint 0xe900 ซ้ำ', issues)
        self.assertIn('ชื่อคลาส "a" ซ้ำ', issues)
        self.assertIn('"b c"', issues)

    def test_save_keeps_unknown_fields(self):
        p = make_project([{'name': 'a', 'code': 0xE900}])
        p.raw['icons'][0]['custom'] = {'keep': True}
        with tempfile.TemporaryDirectory() as tmp:
            path = p.save(Path(tmp) / 'selection.json')
            self.assertEqual(Project.load(path).raw, p.raw)


class BuildTest(unittest.TestCase):
    def setUp(self):
        self.project = make_project([
            {'name': 'box', 'code': 0xE900},
            {'name': 'wide, alias', 'code': 0xE901, 'width': 1333},
            {'name': 'quote', 'code': 0x22, 'grid': 24},
        ])
        self.result = build.build(self.project)
        self.font = TTFont(io.BytesIO(self.result.ttf))

    def test_cmap_and_advances(self):
        cmap = self.font.getBestCmap()
        self.assertEqual(set(cmap), {0xE900, 0xE901, 0x22})
        self.assertEqual(self.font['hmtx'][cmap[0xE901]][0], 1333)

    def test_geometry(self):
        glyf = self.font['glyf']
        box = glyf[self.font.getBestCmap()[0xE900]]
        self.assertEqual((box.xMin, box.yMin, box.xMax, box.yMax), (0, -64, 1024, 960))
        quote = glyf[self.font.getBestCmap()[0x22]]
        self.assertEqual((quote.yMin, quote.yMax), (-85, 939))   # grid 24 เลื่อนลง 21.33

    def test_deterministic(self):
        again = build.build(self.project)
        self.assertEqual(again.ttf, self.result.ttf)
        self.assertEqual(again.woff2, self.result.woff2)

    def test_woff2_round_trip(self):
        woff2 = TTFont(io.BytesIO(self.result.woff2))
        self.assertEqual(woff2.flavor, 'woff2')
        self.assertEqual(woff2.getBestCmap(), self.font.getBestCmap())

    def test_css(self):
        text = self.result.css
        self.assertIn(f"url('fonts/test.woff2?{self.result.version}') format('woff2')", text)
        self.assertIn('.icon-wide:before,\n.icon-alias:before {\n  content: "\\e901";', text)
        self.assertIn('content: "\\22";', text)
        self.assertNotIn('.eot', text)
        rules = [r for r in css.parse(text) if r.content]
        self.assertEqual({r.code for r in rules}, {0xE900, 0xE901, 0x22})

    def test_write_like_nowjs(self):
        """โครงโฟลเดอร์ผลลัพธ์เหมือน Now/css: fonts.css + fonts/<family>.{ttf,woff2} + index.html ที่อ้าง fonts.css"""
        with tempfile.TemporaryDirectory() as tmp:
            files = build.write(self.result, self.project, tmp)
            self.assertEqual(sorted(Path(f).relative_to(tmp).as_posix() for f in files),
                             ['fonts.css', 'fonts/test.ttf', 'fonts/test.woff2', 'index.html'])
            self.assertEqual((Path(tmp) / 'fonts.css').read_text(encoding='utf-8'), self.result.css)
            self.assertIn('fonts.css', (Path(tmp) / 'index.html').read_text(encoding='utf-8'))

    def test_invalid_project_refused(self):
        with self.assertRaises(ValueError):
            build.build(make_project([{'name': 'a', 'code': 0xE900}, {'name': 'b', 'code': 0xE900}]))


class CssParseTest(unittest.TestCase):
    def test_parse(self):
        rules = css.parse('@import url("x.css");\n/* c */ .icon-a:before, .icon-b:before { content: "\\e909"; }'
                          '.icon-bold:before{content:"B";font-weight:bold}')
        self.assertEqual(rules[0].selectors, ['.icon-a:before', '.icon-b:before'])
        self.assertEqual(rules[0].code, 0xE909)
        self.assertIsNone(rules[1].code)
        self.assertEqual(css.class_of('.icon-a::before', 'icon-'), 'a')
        self.assertIsNone(css.class_of('[data-x]:before', 'icon-'))

    def test_pua_codes(self):
        self.assertEqual(css.pua_codes('a:before{content:"\\e678"} b:before{content:"\\2014"}'), {0xE678})


@unittest.skipUnless(HAS_NOWJS, 'ไม่พบ icomoon ของ Now.js')
class NowJsRoundTripTest(unittest.TestCase):
    """build จาก selection.json เดิมโดยไม่แก้อะไร ต้องได้ฟอนต์ที่ใช้แทนของเดิมได้"""

    @classmethod
    def setUpClass(cls):
        cls.project = Project.load(NOWJS_CSS / 'selection.json')
        cls.result = build.build(cls.project)
        cls.report = verify(cls.project, cls.result.ttf, NOWJS_CSS / 'fonts' / 'icomoon.ttf',
                            NOWJS_CSS / 'fonts.css',
                            [NOWJS_CSS / 'components.css', NOWJS_CSS / 'reset.css'])

    def test_no_errors(self):
        errors = [f.message for f in self.report.findings if f.level == 'error']
        self.assertEqual(errors, [])

    def test_every_icon_class_matches(self):
        n = sum(len(i.names) for i in self.project.icons)       # รวมชื่อเรียกแทน
        self.assertEqual(self.report.stats['คลาสที่ตรงกับ fonts.css'], f'{n} / {n}')

    def test_detects_broken_glyph(self):
        """ตัวตรวจต้องจับรูปที่ผิดได้ — สลับเส้นของสองไอคอนแล้วต้องมี error"""
        raw = Project.load(NOWJS_CSS / 'selection.json').raw
        a, b = raw['icons'][0]['icon'], raw['icons'][1]['icon']
        a['paths'], b['paths'] = b['paths'], a['paths']
        broken = Project(raw)
        report = verify(broken, build.build(broken).ttf, NOWJS_CSS / 'fonts' / 'icomoon.ttf')
        self.assertFalse(report.ok)


CHROME = shutil.which('google-chrome') or shutil.which('chromium-browser') or shutil.which('chromium')


@unittest.skipUnless(CHROME and HAS_NOWJS, 'ไม่พบ Chrome หรือ icomoon ของ Now.js')
class BrowserLoadTest(unittest.TestCase):
    """เบราว์เซอร์ตรวจฟอนต์ด้วย OTS ก่อนใช้ — ฟอนต์ที่ไม่ผ่านจะโหลดไม่ขึ้นทั้งที่ fontTools อ่านได้"""

    def test_chrome_loads_woff2(self):
        project = Project.load(NOWJS_CSS / 'selection.json')
        result = build.build(project)
        data = base64.b64encode(result.woff2).decode()
        probe = ''.join(chr(i.code) for i in project.icons[:5]).encode('unicode_escape').decode()
        html = f'''<!DOCTYPE html><body><script>
new FontFace('t', 'url(data:font/woff2;base64,{data})').load().then(f => {{
  document.fonts.add(f);
  document.body.textContent = 'RESULT:' + f.status + ':' + document.fonts.check('16px t', '{probe}');
}}).catch(e => document.body.textContent = 'RESULT:error:' + e);
</script></body>'''
        with tempfile.TemporaryDirectory() as tmp:
            page = Path(tmp) / 'probe.html'
            page.write_text(html, encoding='utf-8')
            out = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-sandbox',
                                  f'--user-data-dir={tmp}/profile', '--virtual-time-budget=5000',
                                  '--dump-dom', page.as_uri()],
                                 capture_output=True, text=True, timeout=60).stdout
        self.assertIn('RESULT:loaded:true', out)


if __name__ == '__main__':
    unittest.main()
