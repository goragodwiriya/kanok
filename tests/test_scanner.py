"""ทดสอบตัวสแกนการใช้งาน และการแก้ไขชุดไอคอน (เปลี่ยนชื่อ ลบ ตั้งค่า)"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from vector_font import scanner
from vector_font.project import FIRST_CODE, META_KEY, Project


class ScannerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = self.root = Path(self.tmp.name)
        files = {
            'a/page.php': '<i class="icon-edit"></i>\n<span class="btn icon-save">x</span>\n',
            'a/app.js': "el.className = 'icon-edit';\nconst k = 'icon-sex-' + sex;\nconst d = 'icon-' + name;\n",
            'a/style.css': '.icon-edit:before { content: "\\e900"; }\n.icon-save::before{content:"\\e901"}\n'
                           '[data-icon-type] {}\n.x { --icon-size: 2px }\n'
                           '/* theme */ [data-theme="dark"]:before,\n.icon-day:before { content: "\\e9d4"; }\n'
                           '.close:after { content: "\\e678"; font-family: icomoon }\n.dash:before{content:"\\2014"}\n',
            'a/catalog.html': ''.join(f'<i class="icon-n{i}"></i>' for i in range(scanner.CATALOG_NAMES + 1)),
            'a/node_modules/lib.js': "'icon-edit'",
            'a/.hidden/x.js': "'icon-edit'",
            'a/readme.md': 'icon-edit',
        }
        for name, text in files.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)

    def tearDown(self):
        self.tmp.cleanup()

    def test_counts_usage_not_definitions(self):
        u = scanner.scan([self.root], 'icon-')
        self.assertEqual(u.counts['edit'], 2)          # page.php + app.js (ไม่นับ css :before, node_modules, .hidden, .md)
        self.assertEqual(u.counts['save'], 1)
        self.assertNotIn('type', u.counts)              # data-icon-type
        self.assertNotIn('size', u.counts)              # --icon-size
        self.assertEqual([(h.path.name, h.line) for h in u.hits_for(['save'])], [('page.php', 2)])

    def test_css_codepoint_references(self):
        """CSS ที่อ้าง codepoint ตรง ๆ นับเป็นการใช้ — ยกเว้นกฎที่กำหนดรูปของคลาสไอคอน"""
        u = scanner.scan([self.root], 'icon-')
        self.assertEqual(u.code_counts[0xE9D4], 1)       # theme selector + .icon-day
        self.assertEqual(u.code_counts[0xE678], 1)       # .close:after
        self.assertNotIn(0xE900, u.code_counts)          # .icon-edit:before = นิยาม
        self.assertNotIn(0x2014, u.code_counts)          # ไม่ใช่ PUA
        self.assertEqual(u.count(['day'], 0xE9D4), 1)
        self.assertEqual([(h.path.name, h.line) for h in u.hits_for([], 0xE678)], [('style.css', 7)])

    def test_partial_and_catalog(self):
        u = scanner.scan([self.root], 'icon-')
        self.assertEqual(u.partial['sex-'], 1)
        self.assertEqual(u.maybe_dynamic(['sex-m', 'other']), ['sex-'])
        self.assertEqual([p.name for p in u.catalogs], ['catalog.html'])
        self.assertNotIn('n1', u.counts)

    def test_unknown_and_relative(self):
        u = scanner.scan([self.root], 'icon-')
        self.assertEqual(u.unknown({'edit'}), [('save', 1)])
        self.assertEqual(u.relative(self.root / 'a' / 'page.php'), 'a/page.php')

    def test_cancel(self):
        for i in range(1200):
            (self.root / 'a' / f'f{i}.js').write_text('x')
        u = scanner.scan([self.root], 'icon-', cancel=lambda: True)
        self.assertTrue(u.cancelled)


class ProjectEditTest(unittest.TestCase):
    def project(self) -> Project:
        p = Project.new('t')
        for i, name in enumerate(['a', 'b', 'c']):
            p.raw['icons'].append({'icon': {'paths': ['M0 0h9v9H0z'], 'tags': []},
                                   'properties': {'name': name, 'code': FIRST_CODE + i}, 'iconIdx': i})
        return p

    def test_set_names(self):
        p = self.project()
        p.set_names(FIRST_CODE, ['a', 'alpha'])
        self.assertEqual(p.find(FIRST_CODE).names, ['a', 'alpha'])
        for bad in ([], ['b'], ['x y'], ['q', 'q']):
            with self.assertRaises(ValueError):
                p.set_names(FIRST_CODE, bad)
        self.assertEqual(p.find(FIRST_CODE).names, ['a', 'alpha'])

    def test_remove_keeps_codes_retired(self):
        p = self.project()
        self.assertEqual(p.remove({FIRST_CODE + 2}), 1)
        self.assertEqual(p.raw[META_KEY]['lastCode'], FIRST_CODE + 2)
        self.assertEqual(p.next_code(), FIRST_CODE + 3)
        self.assertEqual([r['iconIdx'] for r in p.raw['icons']], [0, 1])

    def test_family_prefix(self):
        p = self.project()
        p.set_family('my-icons')
        p.set_prefix('mi-')
        self.assertEqual((p.family, p.prefix), ('my-icons', 'mi-'))
        for bad in ('', '1x', 'a b'):
            with self.assertRaises(ValueError):
                p.set_prefix(bad)

    def test_save_atomic_and_path(self):
        p = self.project()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'sel.json'
            p.save(path)
            self.assertEqual(p.path, path)
            self.assertEqual(json.loads(path.read_text())['icons'][0]['properties']['name'], 'a')
            self.assertEqual(sorted(x.name for x in Path(tmp).iterdir()), ['sel.json'])


if __name__ == '__main__':
    unittest.main()
