"""AI ผ่าน OpenRouter (ไม่บังคับใช้ — ไม่ตั้งค่าโปรแกรมก็ทำงานครบ)

- แนะนำชื่อ/คำค้นไทย-อังกฤษจากภาพไอคอน (ต้องใช้โมเดลที่ดูภาพได้)
- สร้างไอคอนจากข้อความ: โมเดลเขียน SVG หลายแบบ แต่ละแบบผ่าน importer.svg_to_icon เหมือนไฟล์ที่นำเข้า
  ผลเป็นร่างเสมอ — ผู้ใช้เลือก แก้ แล้วจึงเพิ่มเข้าชุด

ความปลอดภัยและความเป็นส่วนตัว
- API key เก็บที่ ~/.config/vector-font/ai.json สิทธิ์ 600 (โฟลเดอร์ 700) นอก htdocs และไม่อยู่ใน repo
- ส่งไปแค่ภาพ/path ของไอคอนกับข้อความคำสั่ง หัว attribution ใช้ชื่อโปรแกรมทั่วไป ไม่มีข้อมูลผู้ใช้
- คำตอบของโมเดลเป็นข้อมูลภายนอก: ใช้เฉพาะ SVG ที่ผ่าน picosvg (ไม่อ่าน entity ภายนอก) และ JSON ที่ตรวจรูปแล้ว

API อ้างอิงเอกสาร OpenRouter (อ่าน 2026-12-07): POST /api/v1/chat/completions, GET /api/v1/models
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Callable

API = 'https://openrouter.ai/api/v1'
APP_TITLE = 'Vector Font'
CONFIG_DIR = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'vector-font'
CONFIG_FILE = CONFIG_DIR / 'ai.json'
BATCH = 12                  # ไอคอนต่อคำขอตอนแนะนำคำค้น
MAX_EXAMPLE_PATH = 1800     # ตัวอย่างสไตล์ที่ path ยาวกว่านี้ไม่ส่ง (เปลือง token)

ERRORS = {
    400: 'คำขอไม่ถูกต้อง',
    401: 'API key ไม่ถูกต้องหรือถูกปิด',
    402: 'เครดิตไม่พอ — เติมเครดิตที่ openrouter.ai',
    403: 'ถูกปฏิเสธ (สิทธิ์ หรือถูกกรองเนื้อหา)',
    404: 'ใช้โมเดลนี้ไม่ได้ (ไม่พบ หรือเป็นรุ่นที่ใช้กับการสนทนาไม่ได้ เช่น :batch) — เลือกโมเดลใหม่ในตั้งค่า AI',
    408: 'หมดเวลารอ',
    413: 'คำขอใหญ่เกิน',
    429: 'ส่งถี่เกิน — รอสักครู่แล้วลองใหม่',
    502: 'โมเดลที่เลือกล่มหรือตอบผิดรูป',
    503: 'ไม่มีผู้ให้บริการที่ตรงเงื่อนไขในตอนนี้',
}


class AiError(Exception):
    pass


# ---------------------------------------------------------------- ค่าตั้ง

@dataclass
class AiConfig:
    api_key: str = ''
    model: str = ''
    vision: bool = False        # โมเดลที่เลือกรับภาพได้ (จากรายชื่อโมเดล)
    effort: str = ''            # ระดับการคิดที่ส่งไป (reasoning.effort) — ว่าง = ไม่ส่ง ใช้ค่าของโมเดล
    checked: str = ''           # รหัสโมเดลที่ vision/effort มาจากรายชื่อจริงแล้ว (ต่างจาก model = ต้องตรวจใหม่)
    image_model: str = ''       # โมเดลสร้างภาพ (POST /api/v1/images) — ว่าง = ยังไม่ตั้ง
    image_n: int = 1            # จำนวนภาพสูงสุดต่อคำขอของโมเดลนั้น
    image_svg: bool = False     # โมเดลส่ง SVG ได้ตรง (ไม่ต้องแปลงจากภาพ)

    @property
    def ready(self) -> bool:
        return bool(self.api_key and self.model)


def load_config(path: Path | None = None) -> AiConfig:
    path = path or CONFIG_FILE
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return AiConfig(**{k: v for k, v in data.items() if k in AiConfig.__dataclass_fields__})
    except (OSError, ValueError, TypeError):
        return AiConfig()


def save_config(cfg: AiConfig, path: Path | None = None) -> Path:
    """เขียนแบบเฉพาะเจ้าของอ่านได้ (600) — สร้างไฟล์ด้วยสิทธิ์นี้ตั้งแต่แรก ไม่มีช่วงที่คนอื่นอ่านได้"""
    path = path or CONFIG_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(path.parent, 0o700)
    tmp = path.with_name(f'.{path.name}.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        json.dump(asdict(cfg), f, ensure_ascii=False)
    os.replace(tmp, path)
    os.chmod(path, 0o600)
    return path


# ---------------------------------------------------------------- รายชื่อโมเดล

@dataclass
class ModelInfo:
    id: str
    name: str
    created: int = 0
    context_length: int = 0
    input_modalities: list[str] = field(default_factory=list)
    prompt_price: float = 0.0           # USD ต่อ token (-1 = ราคาแปรผัน เช่น openrouter/auto)
    completion_price: float = 0.0
    reasoning: dict | None = None       # {"supported_efforts", "default_effort", "mandatory"} — None = ไม่คิดก่อนตอบ

    @property
    def quick_effort(self) -> str:
        """ระดับการคิดที่ใช้กับงานของโปรแกรมนี้: ปิดถ้าปิดได้ ไม่อย่างนั้นต่ำสุดที่รองรับ

        token ที่ใช้คิดนับรวมใน max_tokens — คิดเยอะจนหมดจะได้คำตอบว่างแต่ยังเสียเงิน
        (ทดสอบจริง 2026-12-07: deepseek-v4.1-flash ค่าเริ่มต้น/ระดับ low คิดจนหมด 6000 token, ปิดแล้วตอบใน 3 วินาที)
        """
        if not self.reasoning:
            return ''
        efforts = self.reasoning.get('supported_efforts') or ['max', 'xhigh', 'high', 'medium', 'low', 'minimal', 'none']
        if 'none' in efforts and not self.reasoning.get('mandatory'):
            return 'none'
        return next((e for e in ('minimal', 'low', 'medium') if e in efforts), '')

    @property
    def vision(self) -> bool:
        return 'image' in self.input_modalities

    def price_text(self) -> str:
        if self.prompt_price < 0 or self.completion_price < 0:
            return 'ราคาแปรผัน'
        if self.prompt_price == 0 and self.completion_price == 0:
            return 'ฟรี'
        return f'${self.prompt_price * 1e6:.2f} / ${self.completion_price * 1e6:.2f} ต่อล้าน token'

    def label(self) -> str:
        return f'{self.name}  —  {self.price_text()}' + ('  · ดูภาพได้' if self.vision else '')

    def note(self) -> str:
        parts = ['ดูภาพได้' if self.vision else 'ดูภาพไม่ได้ (ใช้แนะนำคำค้นไม่ได้)', self.price_text()]
        if self.reasoning:
            effort = self.quick_effort
            parts.append('ปิดการคิดก่อนตอบ' if effort == 'none' else f'คิดก่อนตอบระดับ {effort or "ค่าเริ่มต้น"}')
        return ' · '.join(parts)


def _price(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


CHAT_ENDPOINT = '/api/v1/chat/completions'


def parse_models(data: dict) -> list[ModelInfo]:
    """เฉพาะโมเดลที่ใช้กับ chat completions ได้ — รุ่น :batch ใช้ไม่ได้ (ตอบ 404)"""
    models = []
    for m in data.get('data', []):
        if not isinstance(m, dict) or not m.get('id'):
            continue
        if isinstance(m.get('endpoints'), list) and CHAT_ENDPOINT not in m['endpoints']:
            continue
        arch, pricing = m.get('architecture') or {}, m.get('pricing') or {}
        models.append(ModelInfo(id=str(m['id']), name=str(m.get('name') or m['id']), created=int(m.get('created') or 0),
                                context_length=int(m.get('context_length') or 0),
                                input_modalities=list(arch.get('input_modalities') or []),
                                prompt_price=_price(pricing.get('prompt')),
                                completion_price=_price(pricing.get('completion')),
                                reasoning=m.get('reasoning') if isinstance(m.get('reasoning'), dict) else None))
    return sorted(models, key=lambda x: x.name.lower())


def list_models(timeout: float = 30, opener=urllib.request.urlopen) -> list[ModelInfo]:
    """รายชื่อโมเดลที่ตอบเป็นข้อความ (ไม่ต้องใช้ key)"""
    req = urllib.request.Request(f'{API}/models', headers={'X-OpenRouter-Title': APP_TITLE})
    return parse_models(_send(req, timeout, opener))


def pick_default(models: list[ModelInfo]) -> ModelInfo | None:
    """เลือกโมเดลเริ่มต้นจากรายชื่อจริง: ดูภาพได้ ไม่ใช่ตัวฟรี/ตัวเลือกอัตโนมัติ ตามลำดับผู้ผลิต แล้วเอารุ่นใหม่สุด"""
    usable = [m for m in models if m.vision and m.prompt_price > 0 and not m.id.endswith(':free')]
    for prefix in ('anthropic/claude-sonnet', 'google/gemini', 'openai/gpt'):
        group = [m for m in usable if m.id.startswith(prefix)]
        if group:
            return max(group, key=lambda m: m.created)
    return max(usable, key=lambda m: m.created) if usable else None


def resolve_model(cfg: AiConfig, models: list[ModelInfo] | None = None) -> AiConfig:
    """เติม vision/effort จากรายชื่อโมเดลจริง — ใช้กับค่าตั้งที่บันทึกก่อนมีข้อมูลนี้ หรือพิมพ์รหัสโมเดลเอง"""
    models = list_models() if models is None else models
    info = next((m for m in models if m.id == cfg.model), None)
    if info is None:
        raise AiError(f'ใช้โมเดล {cfg.model} ไม่ได้ — ไม่มีในรายชื่อ หรือเป็นรุ่นที่ใช้กับการสนทนาไม่ได้ (เช่น :batch) '
                      '— เลือกโมเดลใหม่ในตั้งค่า AI')
    return replace(cfg, vision=info.vision, effort=info.quick_effort, checked=info.id)


# ---------------------------------------------------------------- เรียก API

@dataclass
class Reply:
    text: str
    cost: float = 0.0
    model: str = ''


def _send(req: urllib.request.Request, timeout: float, opener) -> dict:
    try:
        with opener(req, timeout=timeout) as resp:
            body = resp.read()
    except urllib.error.HTTPError as e:
        raise AiError(_error_text(e.code, e.read())) from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise AiError(f'เชื่อมต่อ OpenRouter ไม่ได้: {getattr(e, "reason", e)}') from None
    try:
        data = json.loads(body)
    except ValueError:
        raise AiError('OpenRouter ตอบกลับไม่ใช่ JSON') from None
    if isinstance(data, dict) and isinstance(data.get('error'), dict):     # error ระหว่างสร้าง มากับ HTTP 200 ได้
        raise AiError(_error_text(int(data['error'].get('code') or 0), body))
    return data


def _error_text(status: int, body: bytes) -> str:
    message = ''
    try:
        message = str(json.loads(body).get('error', {}).get('message', ''))[:300]
    except (ValueError, AttributeError):
        pass
    head = ERRORS.get(status, f'HTTP {status}')
    return f'{head}: {message}' if message else head


class OpenRouter:
    def __init__(self, api_key: str, model: str, timeout: float = 180, opener=urllib.request.urlopen,
                 effort: str = ''):
        if not api_key or not model:
            raise AiError('ยังไม่ได้ตั้งค่า API key และโมเดล')
        self.api_key, self.model, self.timeout, self.opener = api_key, model, timeout, opener
        self.effort = effort

    @classmethod
    def from_config(cls, cfg: AiConfig | None = None) -> OpenRouter:
        cfg = cfg or load_config()
        return cls(cfg.api_key, cfg.model, effort=cfg.effort)

    def chat(self, messages: list[dict], temperature: float | None = None, max_tokens: int | None = None) -> Reply:
        payload: dict = {'model': self.model, 'messages': messages}
        if temperature is not None:
            payload['temperature'] = temperature        # โมเดลที่ไม่รองรับ OpenRouter ข้ามให้เอง
        if max_tokens is not None:
            payload['max_tokens'] = max_tokens
        if self.effort:
            payload['reasoning'] = {'effort': self.effort}
        req = urllib.request.Request(
            f'{API}/chat/completions', data=json.dumps(payload).encode('utf-8'), method='POST',
            headers={'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json',
                     'X-OpenRouter-Title': APP_TITLE})
        data = _send(req, self.timeout, self.opener)
        try:
            choice = data['choices'][0]
            text = choice['message'].get('content') or ''
        except (KeyError, IndexError, TypeError, AttributeError):
            raise AiError('คำตอบไม่มีข้อความ') from None
        cost = _price((data.get('usage') or {}).get('cost'))
        if not text.strip():
            if choice.get('finish_reason') == 'length':
                raise AiError('โมเดลใช้ token หมดกับการคิดก่อนตอบ จึงไม่มีคำตอบ (ยังเสียค่าใช้จ่าย) — '
                              'เปิดตั้งค่า AI แล้วเลือกโมเดลจากรายชื่ออีกครั้ง โปรแกรมจะลดระดับการคิดให้ '
                              'หรือเลือกโมเดลอื่น')
            raise AiError('โมเดลตอบกลับว่าง')
        return Reply(text=text, cost=cost, model=str(data.get('model') or self.model))

    def images(self, body: dict) -> dict:
        """POST /api/v1/images — ทดสอบจริง 2026-12-07 (เอกสารบางหน้าเขียน /images/generations แต่ path นี้ใช้ได้)"""
        req = urllib.request.Request(
            f'{API}/images', data=json.dumps(body).encode('utf-8'), method='POST',
            headers={'Authorization': f'Bearer {self.api_key}', 'Content-Type': 'application/json',
                     'X-OpenRouter-Title': APP_TITLE})
        return _send(req, self.timeout, self.opener)

    def ping(self) -> Reply:
        """ทดสอบว่าเรียกโมเดลนี้ได้ (คำขอสั้นมาก ค่าใช้จ่ายแทบเป็นศูนย์)"""
        return self.chat([{'role': 'user', 'content': 'Reply with the single word: ok'}], max_tokens=1000)


def image_part(png: bytes) -> dict:
    return {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + base64.b64encode(png).decode()}}


def extract_json(text: str):
    """JSON จากคำตอบ — ยอมรับ code fence และข้อความนำหน้า/ต่อท้าย"""
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip(), flags=re.I | re.M)
    for opener, closer in (('{', '}'), ('[', ']')):
        start, end = text.find(opener), text.rfind(closer)
        if start != -1 and end > start:
            try:
                return json.loads(text[start:end + 1])
            except ValueError:
                continue
    raise AiError('คำตอบไม่ใช่ JSON ที่อ่านได้')


# ---------------------------------------------------------------- แนะนำชื่อ/คำค้น

@dataclass
class Suggestion:
    name: str = ''
    tags_en: list[str] = field(default_factory=list)
    tags_th: list[str] = field(default_factory=list)

    @property
    def tags(self) -> list[str]:
        return self.tags_en + self.tags_th


SUGGEST_SYSTEM = (
    'You label glyphs of a monochrome icon font used by Thai and English web applications. '
    'Describe only what is visible in each picture. Reply with JSON only.')


def _clean_words(values, limit: int) -> list[str]:
    out = []
    for v in values if isinstance(values, list) else []:
        word = re.sub(r'\s+', ' ', str(v).replace(',', ' ')).strip()[:40]
        if word and word.lower() not in (w.lower() for w in out):
            out.append(word)
    return out[:limit]


def suggest(client: OpenRouter, items: list[tuple[str, bytes, list[str]]],
            progress: Callable[[int, int], None] | None = None) -> tuple[dict[str, Suggestion], float]:
    """items = [(รหัสอ้างอิง, PNG, ชื่อปัจจุบัน)] → ({รหัส: Suggestion}, ค่าใช้จ่ายรวม USD)"""
    from .project import slug
    results: dict[str, Suggestion] = {}
    cost = 0.0
    for start in range(0, len(items), BATCH):
        batch = items[start:start + BATCH]
        content: list[dict] = [{'type': 'text', 'text': (
            'For each icon below give: "name" — a short English kebab-case class name for the picture; '
            '"en" — 3 to 6 English search keywords; "th" — 2 to 5 Thai search keywords. '
            'Reply exactly as {"icons":[{"id":"...","name":"...","en":[...],"th":[...]}]} with every id.')}]
        for ref, png, names in batch:
            content.append({'type': 'text', 'text': f'id {ref} (current class names: {", ".join(names) or "-"})'})
            content.append(image_part(png))
        reply = client.chat([{'role': 'system', 'content': SUGGEST_SYSTEM}, {'role': 'user', 'content': content}],
                            temperature=0.2)
        cost += reply.cost
        data = extract_json(reply.text)
        rows = data.get('icons', []) if isinstance(data, dict) else data
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            ref = str(row.get('id', ''))
            if ref in {r for r, _, _ in batch}:
                results[ref] = Suggestion(name=slug(str(row.get('name', '')))[:48],
                                          tags_en=_clean_words(row.get('en'), 6),
                                          tags_th=_clean_words(row.get('th'), 5))
        if progress:
            progress(min(start + BATCH, len(items)), len(items))
    return results, cost


# ---------------------------------------------------------------- สร้างไอคอนจากข้อความ

GENERATE_SYSTEM = (
    'You draw glyphs for a monochrome icon font. Output exactly one SVG document and nothing else. '
    'Rules: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024"> containing only <path d="..."/> '
    'elements (shapes like <rect>/<circle> are also fine); solid fill only — no stroke, no colours other than '
    'black, no gradients, no <style>, no <text>, no images, no transforms. Holes must be real holes '
    '(use fill-rule="evenodd" or a white shape on top). Keep the drawing roughly within 64..960 on both axes, '
    'centred, simple and legible at 16px, matching the weight and corner style of the examples.')


@dataclass
class Candidate:
    icon: object | None = None          # IconData ที่ผ่านการแปลงแล้ว
    svg: str = ''
    error: str = ''
    cost: float = 0.0


def _example_svgs(examples: list[tuple[str, list[str], float]]) -> list[str]:
    out = []
    for name, paths, width in examples:
        d = ' '.join(paths)
        if d and len(d) <= MAX_EXAMPLE_PATH:
            out.append(f'{name}: <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width:g} 1024">'
                       f'<path d="{d}"/></svg>')
    return out[:5]


def generate(client: OpenRouter, prompt: str, examples: list[tuple[str, list[str], float]], count: int = 4,
             height: float = 1024) -> list[Candidate]:
    """ขอ SVG count แบบพร้อมกัน — แต่ละแบบแปลงด้วย svg_to_icon (เส้น → รูปทึบ, รวมเป็นสีเดียว)"""
    from .importer import svg_to_icon
    from .project import slug
    shots = _example_svgs(examples)
    user = ('Style examples from the same icon set:\n' + '\n'.join(shots) + '\n\n' if shots else '') + \
        f'Draw this icon: {prompt.strip()}'
    messages = [{'role': 'system', 'content': GENERATE_SYSTEM}, {'role': 'user', 'content': user}]
    name = slug(prompt)[:40] or 'ai-icon'

    def one(i: int) -> Candidate:
        try:
            reply = client.chat(messages, temperature=0.6 + 0.1 * i, max_tokens=6000)
        except AiError as e:
            return Candidate(error=str(e))
        m = re.search(r'<svg\b.*?</svg>', reply.text, re.S | re.I)
        if not m:
            return Candidate(error='คำตอบไม่มี SVG', cost=reply.cost)
        try:
            icon = svg_to_icon(m.group(0), name, height, f'AI ({reply.model})')
        except ValueError as e:
            return Candidate(svg=m.group(0), error=f'SVG ใช้ไม่ได้: {e}', cost=reply.cost)
        return Candidate(icon=icon, svg=m.group(0), cost=reply.cost)

    with ThreadPoolExecutor(max_workers=min(4, max(1, count))) as pool:
        return list(pool.map(one, range(count)))


# ---------------------------------------------------------------- สร้างภาพแล้วแปลงเป็นเส้น

@dataclass
class ImageModelInfo:
    id: str
    name: str
    created: int = 0
    n_max: int = 1
    svg: bool = False                   # ส่ง output_format = svg ได้

    def label(self) -> str:
        return self.name + ('  · ได้ SVG ตรง' if self.svg else '')


def parse_image_models(data: dict) -> list[ImageModelInfo]:
    """GET /api/v1/images/models — supported_parameters เป็น object ระบุค่าที่รับ (ไม่ใช่รายชื่อแบบ /models)"""
    models = []
    for m in data.get('data', []):
        if not isinstance(m, dict) or not m.get('id'):
            continue
        params = m.get('supported_parameters') if isinstance(m.get('supported_parameters'), dict) else {}
        n = params.get('n') if isinstance(params.get('n'), dict) else {}
        fmt = params.get('output_format') if isinstance(params.get('output_format'), dict) else {}
        try:
            n_max = max(1, int(n.get('max') or 1))
        except (TypeError, ValueError):
            n_max = 1
        models.append(ImageModelInfo(id=str(m['id']), name=str(m.get('name') or m['id']),
                                     created=int(m.get('created') or 0), n_max=n_max,
                                     svg='svg' in (fmt.get('values') or [])))
    return sorted(models, key=lambda x: x.name.lower())


def list_image_models(timeout: float = 30, opener=urllib.request.urlopen) -> list[ImageModelInfo]:
    req = urllib.request.Request(f'{API}/images/models', headers={'X-OpenRouter-Title': APP_TITLE})
    return parse_image_models(_send(req, timeout, opener))


def image_price(model: str, timeout: float = 30, opener=urllib.request.urlopen) -> float | None:
    """ราคาต่อภาพ (USD) จาก /images/models/<id>/endpoints — None ถ้าคิดแบบอื่น (ต่อ token/megapixel)"""
    req = urllib.request.Request(f'{API}/images/models/{model}/endpoints', headers={'X-OpenRouter-Title': APP_TITLE})
    body = _send(req, timeout, opener)
    data = body.get('data', body)                       # จริง (2026-12-07): {"id", "endpoints": [...]} ไม่มี data ห่อ
    endpoints = data.get('endpoints', []) if isinstance(data, dict) else data
    prices = [float(p['cost_usd']) for ep in endpoints if isinstance(ep, dict) for p in ep.get('pricing') or []
              if isinstance(p, dict) and p.get('billable') == 'output_image' and p.get('unit') == 'image'
              and p.get('cost_usd') is not None]
    return min(prices) if prices else None


TESTED_IMAGE_MODELS = ('recraft/recraft-v4.1-flash', 'black-forest-labs/flux-3-image-klein')


def pick_image_default(models: list[ImageModelInfo]) -> ImageModelInfo | None:
    """ทดสอบจริง 2026-12-07 ("shopping cart"): recraft-v4.1-flash ($0.007) และ flux-3-image-klein ($0.008)
    แปลงเป็นเส้นได้สวย · recraft-v4.1-vector ส่ง SVG ตรงแต่ $0.08 และรูปแปลก
    เลือกตัวที่ทดสอบแล้วก่อน ไม่มีก็ Recraft flash / Flux klein รุ่นใหม่สุด"""
    by_id = {m.id: m for m in models}
    for model_id in TESTED_IMAGE_MODELS:
        if model_id in by_id:
            return by_id[model_id]
    raster = [m for m in models if not m.svg]
    for test in (lambda m: m.id.startswith('recraft/') and 'flash' in m.id,
                 lambda m: m.id.startswith('black-forest-labs/flux') and 'klein' in m.id):
        group = [m for m in raster if test(m)]
        if group:
            return max(group, key=lambda m: m.created)
    pool = raster or models
    return max(pool, key=lambda m: m.created) if pool else None


IMAGE_PROMPT = ('Icon of {subject}. Flat monochrome glyph for an icon font: solid black shapes on a plain white '
                'background, bold simple geometry, no text, no gradients, no shadows, centered with even margins.')
THAI = re.compile(r'[\u0e00-\u0e7f]')


def english_subject(client: OpenRouter | None, prompt: str) -> tuple[str, float]:
    """โมเดลสร้างภาพเข้าใจภาษาอังกฤษดีกว่า — คำอธิบายภาษาไทยให้โมเดลแชตแปลสั้น ๆ ก่อน (ไม่มีโมเดลแชต = ใช้ตามเดิม)"""
    prompt = prompt.strip()
    if client is None or not THAI.search(prompt):
        return prompt, 0.0
    reply = client.chat([{'role': 'user', 'content': 'Translate this icon description into concise English '
                          f'(at most 12 words). Reply with the translation only.\n\n{prompt}'}],
                        temperature=0, max_tokens=400)
    return reply.text.strip().strip('"').splitlines()[0][:200] or prompt, reply.cost


def generate_images(client: OpenRouter, prompt: str, model: str, count: int = 4, n_max: int = 1,
                    svg: bool = False, height: float = 1024, translator: OpenRouter | None = None,
                    trace_options=None) -> list[Candidate]:
    """ให้โมเดลสร้างภาพ count ภาพ แล้วแปลงเป็นเส้น (หรือใช้ SVG ตรงถ้าโมเดลส่งได้)"""
    from . import trace
    from .importer import svg_to_icon
    from .project import slug
    subject, translate_cost = english_subject(translator, prompt)
    name = slug(subject)[:40] or 'ai-icon'
    body = {'model': model, 'prompt': IMAGE_PROMPT.format(subject=subject), 'aspect_ratio': '1:1',
            'response_format': 'b64_json'}
    if svg:
        body['output_format'] = 'svg'
    per_call = max(1, min(count, n_max))
    calls = [per_call] * (count // per_call) + ([count % per_call] if count % per_call else [])

    def one(n: int) -> list[Candidate]:
        try:
            data = client.images({**body, 'n': n})
        except AiError as e:
            return [Candidate(error=str(e))] * n
        items = [d for d in data.get('data', []) if isinstance(d, dict) and d.get('b64_json')]
        cost = _price((data.get('usage') or {}).get('cost')) / max(1, len(items))
        out = []
        for item in items or [{}]:
            if not item:
                out.append(Candidate(error='ไม่ได้ภาพกลับมา'))
                continue
            try:
                raw = base64.b64decode(item['b64_json'])
                source = f'AI ภาพ ({model})'
                if 'svg' in str(item.get('media_type', '')):
                    icon = svg_to_icon(raw, name, height, source)
                else:
                    icon = trace.image_to_icon(raw, name, height, source, trace_options)
                out.append(Candidate(icon=icon, cost=cost))
            except (ValueError, TypeError) as e:
                out.append(Candidate(error=f'แปลงภาพไม่ได้: {e}', cost=cost))
        return out

    with ThreadPoolExecutor(max_workers=min(4, len(calls))) as pool:
        results = [c for group in pool.map(one, calls) for c in group]
    if results and translate_cost:
        results[0].cost += translate_cost
    return results
