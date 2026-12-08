"""ทดสอบการนำไปใช้ (deploy) และช่วง BEGIN/END ใน CSS — ทำในโฟลเดอร์ชั่วคราวเท่านั้น"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kanok import build, css, demo, deploy
from kanok.project import IconData, Project

SQUARE = 'M0 0h1024v1024H0z'
HAND = '.icon-bold:before { content: "B"; font-weight: bold; }\n'


def project() -> Project:
    p = Project.new('demo', 'icon-')
    p.add_icons([IconData('box', [SQUARE], 1024), IconData('dot', ['M512 256a256 256 0 1 1 0 512a256 256 0 1 1 0-512z'], 1024)])
    return p


def css_with_block(p: Project, inner: str = '') -> str:
    begin, end = css.markers(p)
    return f"@import url('fonts/x.css');\n{begin}\n{inner}{end}\n{HAND}"


class BlockTest(unittest.TestCase):
    def test_replace_keeps_hand_written(self):
        p = project()
        text = css.replace_block(css_with_block(p, '.old {}\n'), p, 'v1')
        self.assertTrue(text.startswith("@import url('fonts/x.css');\n/* BEGIN kanok demo */\n@font-face"))
        self.assertIn(".icon-box:before {\n  content: \"\\e900\";", text)
        self.assertNotIn('.old', text)
        self.assertTrue(text.endswith('/* END kanok demo */\n' + HAND))
        self.assertEqual(css.replace_block(text, p, 'v1'), text)          # แทนซ้ำได้ผลเดิม

    def test_markers_required_once(self):
        p = project()
        with self.assertRaises(ValueError):
            css.replace_block(HAND, p, 'v1')
        with self.assertRaises(ValueError):
            css.replace_block(css_with_block(p) + css_with_block(p), p, 'v1')

    def test_legacy_markers_upgraded(self):
        p = project()            # ไฟล์ที่ deploy ด้วยชื่อเดิมของโปรแกรม (vector-font) แทนได้ และได้ตัวกั้นชื่อใหม่
        begin, end = css.markers(p, 'vector-font')
        text = css.replace_block(f'{begin}\n.old {{}}\n{end}\n{HAND}', p, 'v1')
        self.assertTrue(text.startswith('/* BEGIN kanok demo */\n@font-face'))
        self.assertNotIn('vector-font', text)
        self.assertTrue(text.endswith('/* END kanok demo */\n' + HAND))


class FileTest(unittest.TestCase):
    """CSS ทั้งไฟล์เป็นของโปรแกรม (แบบ style.css ของ IcoMoon)"""

    def test_generated_has_base_rule(self):
        text = css.generate(project(), 'v1')
        self.assertTrue(css.is_generated(text))
        self.assertIn(':where([class^="icon-"], [class*=" icon-"]):before {\n  font-family: \'demo\' !important;', text)
        self.assertLess(text.index('@font-face'), text.index(':where('))
        self.assertLess(text.index(':where('), text.index('.icon-box:before'))
        self.assertEqual({r.code for r in css.parse(text) if r.content}, {0xE900, 0xE901})

    def test_new_or_generated_file_written_whole(self):
        p = project()
        whole = css.generate(p, 'v2')
        self.assertEqual(css.render_file(None, p, 'v2'), whole)
        self.assertEqual(css.render_file(css.generate(p, 'v1') + '.extra {}\n', p, 'v2'), whole)

    def test_block_without_hand_written_becomes_whole(self):
        p = project()                # ย้ายกฎเขียนมือออกหมดแล้ว เหลือคอมเมนต์ + ช่วงเดิม → เขียนทั้งไฟล์
        begin, end = css.markers(p, 'vector-font')
        text = f'/* ไอคอน */\n{begin}\n.old {{}}\n{end}\n\n'
        self.assertEqual(css.render_file(text, p, 'v1'), css.generate(p, 'v1'))

    def test_hand_written_keeps_block_mode(self):
        p = project()
        text = css_with_block(p)
        self.assertEqual(css.render_file(text, p, 'v1'), css.replace_block(text, p, 'v1'))
        with self.assertRaises(ValueError):
            css.render_file(HAND, p, 'v1')       # ไม่มีทั้งหัวและช่วง → ไม่แตะ


class DemoTest(unittest.TestCase):
    def test_page(self):
        p = project()
        p.icons[0].raw['properties']['name'] = 'box, square'
        result = build.build(p)
        page = demo.render(p, result.woff2, result.version, '../css/fonts.css')
        self.assertTrue(demo.is_generated(page))
        self.assertIn("src: url('data:font/woff2;base64,", page)
        self.assertIn('<i class="icon-box"></i>', page)
        self.assertIn('data-copy="icon-square">square</button>', page)       # ชื่อเรียกแทน
        self.assertIn('data-copy="\\e901">\\e901</button>', page)
        self.assertIn('&lt;link rel="stylesheet" href="../css/fonts.css"&gt;', page)
        self.assertIn("const prefix = 'icon-';", page)
        self.assertEqual(page, demo.render(p, result.woff2, result.version, '../css/fonts.css'))   # ไม่มีเวลาในหน้า


class DeployTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.p = project()
        (self.dir / 'fonts').mkdir()
        (self.dir / 'fonts' / 'demo.ttf').write_bytes(build.build(self.p).ttf)     # ฟอนต์ที่ใช้อยู่
        self.css = self.dir / 'fonts.css'
        self.css.write_text(css_with_block(self.p), encoding='utf-8')

    def tearDown(self):
        self.tmp.cleanup()

    def test_apply_then_nothing_to_do(self):
        plan = deploy.plan(self.p, self.css)
        self.assertTrue(plan.ok)
        self.assertEqual(sorted(p.name for p in plan.files), ['demo.woff2', 'fonts.css', 'index.html'])  # ttf เหมือนเดิม
        self.assertEqual(plan.notes, [])
        deploy.apply(plan)
        self.assertTrue(demo.is_generated((self.dir / 'index.html').read_text(encoding='utf-8')))
        self.assertIn(f"fonts/demo.woff2?{plan.version}", self.css.read_text(encoding='utf-8'))
        self.assertTrue(self.css.read_text(encoding='utf-8').endswith(HAND))
        again = deploy.plan(self.p, self.css)
        self.assertEqual(again.files, {})
        self.assertEqual(sorted(p.name for p in self.dir.rglob('.*')), [])          # ไม่มีไฟล์ชั่วคราวค้าง

    def test_whole_file_and_demo_path(self):
        self.css.write_text('/* ไอคอน */\n' + css_with_block(self.p).split('\n', 1)[1].replace(HAND, ''),
                            encoding='utf-8')
        (self.dir / 'index.html').write_text('<html>IcoMoon demo</html>', encoding='utf-8')
        page = self.dir / 'docs' / 'icons.html'
        plan = deploy.plan(self.p, self.css, demo_path=page)
        self.assertEqual(len(plan.notes), 1)                       # fonts.css เปลี่ยนเป็นของโปรแกรมทั้งไฟล์
        deploy.apply(plan)
        self.assertEqual(self.css.read_text(encoding='utf-8'), css.generate(self.p, plan.version))
        self.assertIn('href="../fonts.css"', page.read_text(encoding='utf-8'))
        self.assertEqual((self.dir / 'index.html').read_text(encoding='utf-8'), '<html>IcoMoon demo</html>')
        plan = deploy.plan(self.p, self.css)                       # index.html เดิมไม่ใช่ของ Kanok → แจ้งก่อนเขียนทับ
        self.assertEqual([p.name for p in plan.files], ['index.html'])
        self.assertIn('index.html', plan.notes[0])

    def test_unintended_change_refused(self):
        self.p.raw['icons'][0]['icon']['paths'] = ['M0 0h100v100H0z']               # รูปเพี้ยนโดยไม่ได้ผ่านตัวแก้รูป
        plan = deploy.plan(self.p, self.css)
        self.assertFalse(plan.ok)
        with self.assertRaises(ValueError):
            deploy.apply(plan)
        self.assertNotIn('woff2', self.css.read_text(encoding='utf-8'))

    def test_intended_edit_allowed(self):
        self.p.set_glyph(self.p.icons[0].code, ['M0 0h100v100H0z'], 1024)          # แก้ด้วยตัวแก้รูป = ตั้งใจ
        plan = deploy.plan(self.p, self.css)
        self.assertTrue(plan.ok, plan.report.render())
        self.assertIn('demo.ttf', [p.name for p in plan.files])


if __name__ == '__main__':
    unittest.main()
