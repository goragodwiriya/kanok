"""ทดสอบที่เก็บข้อมูล (XDG) และการย้ายจากชื่อเดิม vector-font — ใช้โฟลเดอร์ชั่วคราวแทน home"""
from __future__ import annotations

import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from kanok import desktop_entry, paths


class MigrateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.env = {'XDG_CONFIG_HOME': str(root / 'config'), 'XDG_DATA_HOME': str(root / 'data'),
                    'XDG_CACHE_HOME': str(root / 'cache')}
        self.patch = mock.patch.dict(os.environ, self.env)
        self.patch.start()
        self.root = root

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def legacy(self):
        conf = self.root / 'config' / 'vector-font'
        conf.mkdir(parents=True, mode=0o700)
        conf.chmod(0o700)
        key = conf / 'ai.json'
        key.write_text('{"api_key": "x"}')
        key.chmod(0o600)
        old_out = self.root / 'data' / 'vector-font' / 'output'
        (conf / 'gui.conf').write_text(f'[General]\nprojects%2Fa="{{\\"output_dir\\": \\"{old_out}/demo\\"}}"\n')
        (old_out / 'demo').mkdir(parents=True)
        (self.root / 'data' / 'vector-font' / 'venv').mkdir()
        (self.root / 'cache' / 'vector-font' / 'theme').mkdir(parents=True)

    def test_moves_config_and_data_keeps_venv(self):
        self.legacy()
        moved = paths.migrate()
        new_conf = self.root / 'config' / 'kanok'
        self.assertEqual(stat.S_IMODE(new_conf.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((new_conf / 'ai.json').stat().st_mode), 0o600)
        self.assertFalse((self.root / 'config' / 'vector-font').exists())
        self.assertTrue((self.root / 'data' / 'kanok' / 'output' / 'demo').is_dir())
        self.assertTrue((self.root / 'data' / 'vector-font' / 'venv').is_dir())     # install.sh ย้ายเอง
        self.assertFalse((self.root / 'data' / 'kanok' / 'venv').exists())
        self.assertFalse((self.root / 'cache' / 'vector-font').exists())
        conf = (new_conf / 'gui.conf').read_text()
        self.assertIn(str(self.root / 'data' / 'kanok' / 'output') + '/demo', conf)
        self.assertNotIn('vector-font', conf)
        self.assertEqual(len(moved), 3)
        self.assertEqual(paths.migrate(), [])                                       # ครั้งที่สองไม่มีอะไรย้าย

    def test_does_not_overwrite_new(self):
        self.legacy()
        new_conf = self.root / 'config' / 'kanok'
        new_conf.mkdir(parents=True)
        (new_conf / 'ai.json').write_text('new')
        paths.migrate()
        self.assertEqual((new_conf / 'ai.json').read_text(), 'new')
        self.assertTrue((self.root / 'config' / 'vector-font' / 'ai.json').is_file())

    def test_nothing_to_migrate(self):
        self.assertEqual(paths.migrate(), [])
        self.assertFalse((self.root / 'config' / 'kanok').exists())


class DesktopEntryTest(unittest.TestCase):
    def test_desktop_text(self):
        text = desktop_entry.desktop_text('/usr/bin/kanok')
        self.assertIn('Exec=/usr/bin/kanok gui %f\n', text)
        self.assertIn(f'Icon={paths.DESKTOP_ID}\n', text)
        self.assertIn('StartupWMClass=kanok\n', text)
        self.assertNotIn('icomoon', text.lower())


if __name__ == '__main__':
    unittest.main()
