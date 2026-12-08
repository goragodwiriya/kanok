"""ทดสอบการนำไปใช้ (deploy) และช่วง BEGIN/END ใน CSS — ทำในโฟลเดอร์ชั่วคราวเท่านั้น"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from kanok import build, css, deploy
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
        self.assertEqual(sorted(p.name for p in plan.files), ['demo.woff2', 'fonts.css'])   # ttf เหมือนเดิม
        deploy.apply(plan)
        self.assertIn(f"fonts/demo.woff2?{plan.version}", self.css.read_text(encoding='utf-8'))
        self.assertTrue(self.css.read_text(encoding='utf-8').endswith(HAND))
        again = deploy.plan(self.p, self.css)
        self.assertEqual(again.files, {})
        self.assertEqual(sorted(p.name for p in self.dir.rglob('.*')), [])          # ไม่มีไฟล์ชั่วคราวค้าง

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
