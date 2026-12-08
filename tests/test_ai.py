"""ทดสอบ AI (OpenRouter) ด้วยคำตอบจำลอง — ไม่เรียกเครือข่ายจริง ไม่มีค่าใช้จ่าย

รูปแบบคำขอ/คำตอบตามเอกสาร OpenRouter: POST /api/v1/chat/completions, GET /api/v1/models,
error = {"error": {"code", "message"}} (มากับ HTTP 200 ได้)
"""
from __future__ import annotations

import io
import json
import os
import shutil
import stat
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from vector_font import ai

try:
    import picosvg  # noqa: F401
    HAS_PICOSVG = True
except ImportError:
    HAS_PICOSVG = False

try:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication, QDialog

    from vector_font import gui
    from vector_font.ai_dialogs import GenerateDialog, SuggestDialog
except ImportError:
    gui = None

from tests.test_engine import HAS_NOWJS, NOWJS_CSS

LUCIDE_PLUS = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
               'stroke-width="2"><path d="M12 5v14M5 12h14"/></svg>')


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeOpener:
    """แทน urllib.request.urlopen — เก็บคำขอไว้ตรวจ และตอบตามที่ตั้ง"""

    def __init__(self, body=None, status=200):
        self.body, self.status, self.requests = body, status, []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        data = json.dumps(self.body).encode() if not isinstance(self.body, bytes) else self.body
        if self.status != 200:
            raise urllib.error.HTTPError(req.full_url, self.status, 'error', {}, io.BytesIO(data))
        return FakeResponse(data)


def completion(text: str, cost: float = 0.001) -> dict:
    return {'id': 'gen-1', 'object': 'chat.completion', 'model': 'test/model',
            'choices': [{'message': {'role': 'assistant', 'content': text}, 'finish_reason': 'stop'}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 20, 'total_tokens': 30, 'cost': cost}}


class FakeClient:
    """แทน OpenRouter — reply(messages, temperature) คืนข้อความ"""
    model = 'test/model'

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def chat(self, messages, temperature=None, max_tokens=None):
        self.calls.append((messages, temperature))
        text = self.reply(messages, temperature)
        if isinstance(text, Exception):
            raise text
        return ai.Reply(text=text, cost=0.002, model=self.model)


class ConfigTest(unittest.TestCase):
    def test_save_private_and_load(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'cfg' / 'ai.json'
            ai.save_config(ai.AiConfig(api_key='sk-or-secret', model='a/b', vision=True), path)
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(path.parent.stat().st_mode), 0o700)
            cfg = ai.load_config(path)
            self.assertEqual((cfg.api_key, cfg.model, cfg.vision, cfg.ready), ('sk-or-secret', 'a/b', True, True))
            self.assertEqual(sorted(p.name for p in path.parent.iterdir()), ['ai.json'])
        self.assertFalse(ai.load_config(Path(tmp) / 'missing.json').ready)

    def test_config_outside_web_root(self):
        self.assertNotIn('htdocs', str(ai.CONFIG_FILE))


class ClientTest(unittest.TestCase):
    def test_chat_request_and_reply(self):
        opener = FakeOpener(completion('สวัสดี', 0.0042))
        reply = ai.OpenRouter('sk-or-key', 'test/model', opener=opener).chat(
            [{'role': 'user', 'content': 'hi'}], temperature=0.3)
        self.assertEqual((reply.text, reply.cost, reply.model), ('สวัสดี', 0.0042, 'test/model'))
        req = opener.requests[0]
        self.assertEqual(req.full_url, 'https://openrouter.ai/api/v1/chat/completions')
        self.assertEqual(req.get_method(), 'POST')
        headers = {k.lower(): v for k, v in req.header_items()}
        self.assertEqual(headers['authorization'], 'Bearer sk-or-key')
        self.assertEqual(headers['x-openrouter-title'], 'Vector Font')
        self.assertNotIn('http-referer', headers)       # ไม่ส่งข้อมูลที่ระบุตัวผู้ใช้/เว็บ
        body = json.loads(req.data)
        self.assertEqual((body['model'], body['temperature']), ('test/model', 0.3))

    def test_http_errors_in_thai(self):
        for status, words in ((401, 'API key'), (402, 'เครดิต'), (429, 'ถี่')):
            opener = FakeOpener({'error': {'code': status, 'message': 'upstream says no'}}, status)
            with self.assertRaises(ai.AiError) as ctx:
                ai.OpenRouter('k', 'm', opener=opener).chat([])
            self.assertIn(words, str(ctx.exception))
            self.assertIn('upstream says no', str(ctx.exception))

    def test_error_inside_http_200(self):
        opener = FakeOpener({'error': {'code': 502, 'message': 'provider crashed'}})
        with self.assertRaises(ai.AiError) as ctx:
            ai.OpenRouter('k', 'm', opener=opener).chat([])
        self.assertIn('provider crashed', str(ctx.exception))

    def test_network_error(self):
        def down(req, timeout=None):
            raise urllib.error.URLError('no route')
        with self.assertRaises(ai.AiError):
            ai.OpenRouter('k', 'm', opener=down).chat([])

    def test_needs_key_and_model(self):
        with self.assertRaises(ai.AiError):
            ai.OpenRouter('', 'm')

    def test_extract_json(self):
        self.assertEqual(ai.extract_json('```json\n{"a": 1}\n```'), {'a': 1})
        self.assertEqual(ai.extract_json('Here you go: [1, 2] thanks'), [1, 2])
        with self.assertRaises(ai.AiError):
            ai.extract_json('no json here')


class ModelsTest(unittest.TestCase):
    DATA = {'data': [
        {'id': 'openai/gpt-x', 'name': 'GPT X', 'created': 5, 'context_length': 8192,
         'architecture': {'input_modalities': ['text', 'image'], 'output_modalities': ['text']},
         'pricing': {'prompt': '0.000002', 'completion': '0.000008', 'request': '0'}},
        {'id': 'anthropic/claude-sonnet-old', 'name': 'Sonnet old', 'created': 1,
         'architecture': {'input_modalities': ['text', 'image']}, 'pricing': {'prompt': '0.000003', 'completion': '0.000015'}},
        {'id': 'anthropic/claude-sonnet-new', 'name': 'Sonnet new', 'created': 9,
         'architecture': {'input_modalities': ['text', 'image']}, 'pricing': {'prompt': '0.000003', 'completion': '0.000015'}},
        {'id': 'meta/text-only', 'name': 'Text only', 'architecture': {'input_modalities': ['text']},
         'pricing': {'prompt': '0', 'completion': '0'}},
        {'id': 'openrouter/auto', 'name': 'Auto', 'architecture': {'input_modalities': ['text', 'image']},
         'pricing': {'prompt': '-1', 'completion': '-1'}},
    ]}

    def test_parse_and_pick(self):
        opener = FakeOpener(self.DATA)
        models = ai.list_models(opener=opener)
        self.assertEqual(opener.requests[0].full_url, 'https://openrouter.ai/api/v1/models')
        self.assertNotIn('Authorization', dict(opener.requests[0].header_items()))
        by = {m.id: m for m in models}
        self.assertTrue(by['openai/gpt-x'].vision)
        self.assertFalse(by['meta/text-only'].vision)
        self.assertEqual(by['openai/gpt-x'].price_text(), '$2.00 / $8.00 ต่อล้าน token')
        self.assertEqual(by['meta/text-only'].price_text(), 'ฟรี')
        self.assertEqual(by['openrouter/auto'].price_text(), 'ราคาแปรผัน')
        self.assertEqual(ai.pick_default(models).id, 'anthropic/claude-sonnet-new')


class ReasoningAndBatchTest(unittest.TestCase):
    """แก้ตามที่ทดสอบจริง 2026-12-07: รุ่น :batch ตอบ 404, โมเดลที่คิดก่อนตอบใช้ token หมดจนคำตอบว่าง"""
    DATA = {'data': [
        {'id': 'deepseek/flash', 'name': 'Flash', 'endpoints': ['/api/v1/chat/completions'],
         'architecture': {'input_modalities': ['text', 'image']}, 'pricing': {'prompt': '0.00000005', 'completion': '0.0000005'},
         'reasoning': {'mandatory': False, 'supported_efforts': ['max', 'high', 'low', 'none'], 'default_effort': 'high'}},
        {'id': 'deepseek/flash:batch', 'name': 'Flash batch', 'endpoints': ['/api/v1/batches'],
         'architecture': {'input_modalities': ['text', 'image']}, 'pricing': {'prompt': '0.00000005', 'completion': '0.0000001'}},
        {'id': 'anthropic/sonnet', 'name': 'Sonnet', 'endpoints': ['/api/v1/chat/completions', '/api/v1/messages'],
         'architecture': {'input_modalities': ['text', 'image']}, 'pricing': {'prompt': '0.000002', 'completion': '0.00001'},
         'reasoning': {'mandatory': True, 'supported_efforts': ['high', 'medium', 'low'], 'default_effort': 'high'}},
        {'id': 'plain/model', 'name': 'Plain', 'architecture': {'input_modalities': ['text']},
         'pricing': {'prompt': '0.000001', 'completion': '0.000002'}},
    ]}

    def test_batch_models_filtered_and_efforts(self):
        by = {m.id: m for m in ai.parse_models(self.DATA)}
        self.assertNotIn('deepseek/flash:batch', by)
        self.assertEqual(by['deepseek/flash'].quick_effort, 'none')      # ปิดได้ = ปิด
        self.assertEqual(by['anthropic/sonnet'].quick_effort, 'low')     # บังคับคิด = ระดับต่ำสุดที่รองรับ
        self.assertEqual(by['plain/model'].quick_effort, '')             # ไม่คิดก่อนตอบ = ไม่ส่ง
        self.assertIn('ปิดการคิด', by['deepseek/flash'].note())

    def test_resolve_model(self):
        models = ai.parse_models(self.DATA)
        cfg = ai.resolve_model(ai.AiConfig('k', 'anthropic/sonnet'), models)
        self.assertEqual((cfg.vision, cfg.effort, cfg.checked), (True, 'low', 'anthropic/sonnet'))
        with self.assertRaises(ai.AiError) as ctx:
            ai.resolve_model(ai.AiConfig('k', 'deepseek/flash:batch'), models)
        self.assertIn(':batch', str(ctx.exception))

    def test_effort_sent(self):
        opener = FakeOpener(completion('ok'))
        ai.OpenRouter('k', 'deepseek/flash', opener=opener, effort='none').chat([])
        self.assertEqual(json.loads(opener.requests[0].data)['reasoning'], {'effort': 'none'})
        opener = FakeOpener(completion('ok'))
        ai.OpenRouter('k', 'plain/model', opener=opener).chat([])
        self.assertNotIn('reasoning', json.loads(opener.requests[0].data))

    def test_empty_reply_after_thinking(self):
        body = completion('')
        body['choices'][0]['finish_reason'] = 'length'
        with self.assertRaises(ai.AiError) as ctx:
            ai.OpenRouter('k', 'm', opener=FakeOpener(body)).chat([])
        self.assertIn('การคิด', str(ctx.exception))

    def test_batch_404_message(self):
        opener = FakeOpener({'error': {'code': 404, 'message': 'cannot be used with the chat/completions endpoint'}}, 404)
        with self.assertRaises(ai.AiError) as ctx:
            ai.OpenRouter('k', 'deepseek/flash:batch', opener=opener).chat([])
        self.assertIn('เลือกโมเดลใหม่', str(ctx.exception))


class SuggestTest(unittest.TestCase):
    def test_batches_and_sanitises(self):
        def reply(messages, temperature):
            ids = [part['text'].split()[1] for part in messages[1]['content'][1:] if part['type'] == 'text']
            rows = [{'id': i, 'name': f'Icon {i}!', 'en': ['Cart', 'cart', 'a, b'], 'th': ['รถเข็น']} for i in ids]
            return '```json\n' + json.dumps({'icons': rows}, ensure_ascii=False) + '\n```'
        client = FakeClient(reply)
        items = [(str(i), b'\x89PNG fake', [f'n{i}']) for i in range(13)]
        seen = []
        results, cost = ai.suggest(client, items, lambda n, total: seen.append((n, total)))
        self.assertEqual(len(client.calls), 2)                    # 12 + 1
        self.assertEqual(seen, [(12, 13), (13, 13)])
        self.assertAlmostEqual(cost, 0.004)
        s = results['3']
        self.assertEqual((s.name, s.tags_en, s.tags_th), ('icon-3', ['Cart', 'a b'], ['รถเข็น']))
        first = client.calls[0][0][1]['content']
        self.assertTrue(first[2]['image_url']['url'].startswith('data:image/png;base64,'))


@unittest.skipUnless(HAS_PICOSVG, 'ไม่มี picosvg')
class GenerateTest(unittest.TestCase):
    def test_candidates(self):
        def reply(messages, temperature):
            i = round((temperature - 0.6) * 10)
            if i == 0:
                return 'Sure! Here is the icon:\n```svg\n' + LUCIDE_PLUS + '\n```'
            if i == 1:
                return 'I cannot draw that.'
            return ai.AiError('ส่งถี่เกิน')
        client = FakeClient(reply)
        examples = [('box', ['M0 0h1024v1024H0z'], 1024), ('huge', ['M0 0' + 'L1 1' * 1000], 1024)]
        out = ai.generate(client, 'plus sign', examples, count=3)
        self.assertEqual(len(out), 3)
        self.assertIsNotNone(out[0].icon)
        self.assertEqual((out[0].icon.name, out[0].icon.width), ('plus-sign', 1024))
        self.assertIn('ไม่มี SVG', out[1].error)
        self.assertIn('ถี่', out[2].error)
        user = client.calls[0][0][1]['content']
        self.assertIn('box: <svg', user)
        self.assertNotIn('huge', user)                            # ตัวอย่าง path ยาวเกินไม่ส่ง
        self.assertIn('Draw this icon: plus sign', user)


class ImageModelsTest(unittest.TestCase):
    """รูปแบบจาก GET /api/v1/images/models และ /images/models/<id>/endpoints ที่เรียกจริง 2026-12-07"""
    DATA = {'data': [
        {'id': 'recraft/recraft-v4.1-flash', 'name': 'Recraft flash', 'created': 5,
         'supported_parameters': {'aspect_ratio': {'type': 'enum', 'values': ['1:1']}, 'n': {'type': 'range', 'min': 1, 'max': 6}}},
        {'id': 'recraft/recraft-v4.1-vector', 'name': 'Recraft vector', 'created': 6,
         'supported_parameters': {'output_format': {'type': 'enum', 'values': ['svg']}, 'n': {'type': 'range', 'min': 1, 'max': 6}}},
        {'id': 'google/some-image', 'name': 'Some', 'created': 9, 'supported_parameters': {}},
    ]}

    def test_parse_and_pick(self):
        models = {m.id: m for m in ai.parse_image_models(self.DATA)}
        self.assertEqual((models['recraft/recraft-v4.1-flash'].n_max, models['recraft/recraft-v4.1-flash'].svg), (6, False))
        self.assertTrue(models['recraft/recraft-v4.1-vector'].svg)
        self.assertEqual(models['google/some-image'].n_max, 1)
        self.assertEqual(ai.pick_image_default(list(models.values())).id, 'recraft/recraft-v4.1-flash')
        others = [m for m in models.values() if m.id != 'recraft/recraft-v4.1-flash']
        self.assertEqual(ai.pick_image_default(others).id, 'google/some-image')   # ไม่เลือกตัว SVG ราคาแพง

    def test_price(self):
        body = {'id': 'recraft/recraft-v4.1-flash', 'endpoints': [{'provider_name': 'Recraft', 'pricing': [
            {'billable': 'output_image', 'unit': 'image', 'cost_usd': 0.007}]}]}
        self.assertEqual(ai.image_price('recraft/recraft-v4.1-flash', opener=FakeOpener(body)), 0.007)
        token = {'id': 'x', 'endpoints': [{'pricing': [{'billable': 'output_image', 'unit': 'token', 'cost_usd': 3e-05}]}]}
        self.assertIsNone(ai.image_price('x', opener=FakeOpener(token)))


def png_bytes() -> bytes:
    from PIL import Image, ImageDraw
    img = Image.new('L', (256, 256), 255)
    ImageDraw.Draw(img).rectangle((40, 60, 216, 196), fill=0)
    buf = io.BytesIO()
    img.save(buf, 'PNG')
    return buf.getvalue()


class FakeImageClient(FakeClient):
    def __init__(self, reply, images):
        super().__init__(reply)
        self.images_fn, self.bodies = images, []

    def images(self, body):
        self.bodies.append(body)
        return self.images_fn(body)


@unittest.skipUnless(HAS_PICOSVG, 'ไม่มี picosvg/vtracer')
class GenerateImagesTest(unittest.TestCase):
    def setUp(self):
        try:
            import vtracer  # noqa: F401
        except ImportError:
            self.skipTest('ไม่มี vtracer')

    def test_translate_batch_and_trace(self):
        import base64
        b64 = base64.b64encode(png_bytes()).decode()
        client = FakeImageClient(lambda m, t: 'Trash can with lid', lambda body: {
            'data': [{'b64_json': b64, 'media_type': 'image/png'}] * body['n'], 'usage': {'cost': 0.007 * body['n']}})
        out = ai.generate_images(client, 'ถังขยะมีฝา', 'recraft/recraft-v4.1-flash', count=4, n_max=3,
                                 translator=client)
        self.assertEqual([b['n'] for b in client.bodies], [3, 1])                 # ขอได้ครั้งละ 3 → 3 + 1
        self.assertIn('Trash can with lid', client.bodies[0]['prompt'])            # แปลไทยเป็นอังกฤษก่อน
        self.assertEqual(client.bodies[0]['aspect_ratio'], '1:1')
        self.assertNotIn('output_format', client.bodies[0])
        self.assertEqual(len(out), 4)
        self.assertTrue(all(c.icon is not None for c in out))
        self.assertEqual(out[0].icon.name, 'trash-can-with-lid')
        self.assertAlmostEqual(sum(c.cost for c in out), 0.028 + 0.002)            # ภาพ + ค่าแปล

    def test_svg_output_and_errors(self):
        import base64
        svg = base64.b64encode(LUCIDE_PLUS.encode()).decode()
        client = FakeImageClient(lambda m, t: 'x', lambda body: {'data': [{'b64_json': svg, 'media_type': 'image/svg+xml'}]})
        out = ai.generate_images(client, 'plus', 'recraft/recraft-v4.1-vector', count=1, svg=True)
        self.assertEqual(client.bodies[0]['output_format'], 'svg')
        self.assertIsNotNone(out[0].icon)
        self.assertEqual(client.calls, [])                                         # อังกฤษอยู่แล้ว ไม่ต้องแปล
        failing = FakeImageClient(lambda m, t: 'x', lambda body: (_ for _ in ()).throw(ai.AiError('เครดิตไม่พอ')))
        out = ai.generate_images(failing, 'plus', 'm', count=2, n_max=1)
        self.assertEqual([c.error for c in out], ['เครดิตไม่พอ', 'เครดิตไม่พอ'])

    def test_images_endpoint(self):
        opener = FakeOpener({'data': []})
        ai.OpenRouter('sk-or-k', 'm', opener=opener).images({'model': 'x', 'prompt': 'p'})
        self.assertEqual(opener.requests[0].full_url, 'https://openrouter.ai/api/v1/images')


@unittest.skipUnless(gui is not None and HAS_PICOSVG and HAS_NOWJS, 'ไม่มี PySide6/picosvg หรือ icomoon ของ Now.js')
class AiWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, f'{cls.tmp.name}/settings')
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        path = Path(tempfile.mkdtemp(dir=self.tmp.name)) / 'selection.json'
        shutil.copyfile(NOWJS_CSS / 'selection.json', path)
        self.win = gui.MainWindow()
        self.win.open_file(path)

    def tearDown(self):
        self.win.modified = False
        self.win.close()

    def test_suggest_dialog_and_apply(self):
        def reply(messages, temperature):
            return json.dumps({'icons': [{'id': str(0xE967), 'name': 'motorbike', 'en': ['bike', 'Motorcycle'],
                                          'th': ['มอเตอร์ไซค์']}]}, ensure_ascii=False)
        icons = [self.win.project.find(0xE967)]
        dlg = SuggestDialog(self.win, self.win.project, icons, FakeClient(reply), self.win)
        dlg.job.wait()
        self.app.processEvents()
        _icon, use_tags, tags, use_name = dlg.rows[0]
        self.assertEqual(tags.text(), 'bike, มอเตอร์ไซค์')          # "Motorcycle" ซ้ำกับแท็กเดิม ไม่เสนอซ้ำ
        use_name.setChecked(True)
        chosen = dlg.chosen()
        self.assertEqual(chosen, [(0xE967, ['bike', 'มอเตอร์ไซค์'], 'motorbike')])
        with mock.patch.object(gui.msg, 'info') as info:
            self.win.apply_suggestions(chosen + [(0xE963, [], 'car')])  # car มีไอคอนอื่นใช้ → ข้ามและแจ้ง
        info.assert_called_once()
        icon = self.win.project.find(0xE967)
        self.assertEqual(icon.names, ['motorcycle', 'motorbike'])
        self.assertEqual(icon.tags, ['motorcycle', 'bike', 'มอเตอร์ไซค์'])
        self.win.undo()
        self.assertEqual(self.win.project.find(0xE967).names, ['motorcycle'])

    def test_generate_dialog_adds_icon(self):
        dlg = GenerateDialog(self.win, self.win.project, self.win.ai_examples(),
                             FakeClient(lambda m, t: LUCIDE_PLUS), self.win)
        dlg.prompt.setPlainText('plus')
        dlg.count.setValue(2)
        dlg.start()
        dlg.job.wait()
        self.app.processEvents()
        self.assertEqual(dlg.results.count(), 2)
        dlg.results.setCurrentRow(0)
        dlg.name.setText('plus-ai')
        dlg._finish(edit=False)
        self.assertEqual(dlg.result(), QDialog.DialogCode.Accepted)
        self.win._add_items([dlg.selected().icon])
        added = self.win.selected_icons()
        self.assertEqual([(i.name, i.code) for i in added], [('plus-ai', 0xF246)])
        self.assertTrue(added[0].raw['vectorFont']['source'].startswith('AI (test/model): plus'))


if __name__ == '__main__':
    unittest.main()
