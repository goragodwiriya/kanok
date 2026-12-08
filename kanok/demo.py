"""หน้าตัวอย่างไอคอน (demo) — ไฟล์ HTML ไฟล์เดียว ฝังฟอนต์ WOFF2 และ CSS ที่สร้างไว้ในตัว

ใช้แทนหน้า demo ของ IcoMoon (index.html + demo.css + demo-files/) เปิดจากดิสก์หรือจากเว็บก็ได้ ไม่ต้องมีไฟล์อื่น
วาดด้วยฟอนต์ที่ build จริงผ่านคลาสที่ CSS สร้าง จึงเห็นแบบเดียวกับที่หน้าเว็บจะได้
ค้นหาชื่อ/ชื่อเรียกแทน/codepoint ได้ ปรับขนาด สลับธีม และคลิกเพื่อคัดลอกคลาสหรือ codepoint

เนื้อหาขึ้นกับชุดไอคอนและฟอนต์เท่านั้น (ไม่มีวันเวลา) — deploy ซ้ำโดยไม่เปลี่ยนอะไรจึงได้ไฟล์เดิมทุกไบต์
"""
from __future__ import annotations

import base64
import html
import re

from . import css
from .project import Project

GENERATOR = '<meta name="generator" content="Kanok">'


def is_generated(text: str) -> bool:
    """หน้านี้สร้างโดย Kanok (เขียนทับได้โดยไม่มีอะไรหาย)"""
    return GENERATOR in text


def render(project: Project, woff2: bytes, version: str, css_href: str = 'fonts.css') -> str:
    """css_href: path ของ CSS เทียบกับหน้านี้ — ใช้แสดงในตัวอย่างวิธีใช้เท่านั้น หน้านี้ไม่ได้โหลดไฟล์นั้น"""
    p = project.prefix
    family = project.family
    stem = re.sub(r'[^A-Za-z0-9_-]', '', family) or 'icons'
    font = 'data:font/woff2;base64,' + base64.b64encode(woff2).decode('ascii')
    icon_css = css.generate(project, version, header=False, font_src=font)
    esc = html.escape
    cards = []
    for icon in project.icons:
        name, aliases = icon.names[0], icon.names[1:]
        code = f'{icon.code:x}'
        keys = ' '.join([*icon.names, code]).lower()
        alias_html = ''
        if aliases:
            alias_html = '<span class="alias">หรือ ' + ' '.join(
                f'<button type="button" data-copy="{esc(p + a)}">{esc(a)}</button>' for a in aliases) + '</span>'
        cards.append(
            f'<li data-k="{esc(keys)}">'
            f'<button type="button" class="glyph" data-copy="{esc(p + name)}" aria-label="{esc(p + name)}">'
            f'<i class="{esc(p + name)}"></i></button>'
            f'<button type="button" class="name" data-copy="{esc(p + name)}">{_breakable(name)}</button>'
            f'<button type="button" class="code" data-copy="\\{code}">\\{code}</button>'
            f'{alias_html}</li>')
    n = len(project.icons)
    sample = esc(p + (project.icons[0].names[0] if project.icons else 'name'))
    title = esc(f'{family} — {n} ไอคอน')
    return f'''<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{GENERATOR}
<title>{title}</title>
<style>
{icon_css}
:root {{
  color-scheme: light;
  --bg: #f5f6f8; --surface: #fff; --fg: #1c2230; --muted: #687083; --line: #e2e5eb;
  --accent: #2b62e3; --accent-soft: #2b62e31a; --size: 32px;
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", "Noto Sans Thai", sans-serif;
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
  --bg: #12151b; --surface: #1b1f27; --fg: #e6e9ef; --muted: #959cad; --line: #2b313c;
  --accent: #7aa2ff; --accent-soft: #7aa2ff24;
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; background: var(--bg); color: var(--fg); }}
button {{ font: inherit; color: inherit; background: none; border: 0; padding: 0; cursor: pointer; }}
button:focus-visible, input:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
.bar {{
  position: sticky; top: 0; z-index: 2; display: flex; flex-wrap: wrap; align-items: center; gap: 12px 20px;
  padding: 14px clamp(16px, 4vw, 40px); border-bottom: 1px solid var(--line);
  background: color-mix(in srgb, var(--bg) 82%, transparent); backdrop-filter: blur(12px);
}}
.bar h1 {{ margin: 0; font-size: 18px; font-weight: 650; letter-spacing: -0.01em; }}
.count {{ color: var(--muted); font-variant-numeric: tabular-nums; }}
.search {{ flex: 1 1 260px; display: flex; }}
.search input {{
  width: 100%; padding: 9px 14px; border: 1px solid var(--line); border-radius: 10px;
  background: var(--surface); color: var(--fg); font: inherit;
}}
.size {{ display: flex; align-items: center; gap: 8px; color: var(--muted); }}
.size output {{ min-width: 3.5em; font-variant-numeric: tabular-nums; }}
.size input {{ accent-color: var(--accent); }}
#theme {{
  width: 36px; height: 36px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface);
  font-size: 18px; line-height: 1;
}}
main {{ padding: 24px clamp(16px, 4vw, 40px) 8px; }}
.grid {{
  list-style: none; margin: 0; padding: 0; display: grid; gap: 12px;
  grid-template-columns: repeat(auto-fill, minmax(max(132px, calc(var(--size) * 2.6)), 1fr));
}}
.grid li {{
  display: flex; flex-direction: column; align-items: center; gap: 2px; padding: 14px 8px 10px;
  background: var(--surface); border: 1px solid var(--line); border-radius: 14px; text-align: center;
  transition: border-color .15s, box-shadow .15s, transform .15s;
}}
.grid li:hover {{ border-color: var(--accent); box-shadow: 0 6px 20px -10px var(--accent); transform: translateY(-1px); }}
.grid li[hidden] {{ display: none; }}
.glyph {{
  display: grid; place-items: center; width: 100%; height: calc(var(--size) * 1.8); border-radius: 10px;
  font-size: var(--size);
}}
.glyph:hover {{ background: var(--accent-soft); color: var(--accent); }}
.name {{ max-width: 100%; overflow-wrap: anywhere; font-size: 13px; font-weight: 550; line-height: 1.35; }}
.code {{ color: var(--muted); font: 12px/1.4 ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace; }}
.name:hover, .code:hover, .alias button:hover {{ color: var(--accent); }}
.alias {{ color: var(--muted); font-size: 12px; overflow-wrap: anywhere; }}
.alias button {{ text-decoration: underline dotted; }}
#empty {{ color: var(--muted); text-align: center; padding: 48px 0; }}
footer {{ padding: 24px clamp(16px, 4vw, 40px) 40px; color: var(--muted); }}
footer h2 {{ margin: 0 0 8px; font-size: 14px; color: var(--fg); }}
pre {{
  margin: 0 0 16px; padding: 14px 16px; overflow-x: auto; border: 1px solid var(--line); border-radius: 10px;
  background: var(--surface); color: var(--fg); font: 13px/1.6 ui-monospace, Menlo, Consolas, monospace;
}}
#toast {{
  position: fixed; left: 50%; bottom: 24px; transform: translate(-50%, 16px); opacity: 0; pointer-events: none;
  padding: 10px 16px; border-radius: 10px; background: var(--fg); color: var(--bg); transition: .2s;
}}
#toast.show {{ opacity: 1; transform: translate(-50%, 0); }}
</style>
</head>
<body>
<header class="bar">
  <h1>{esc(family)}</h1>
  <span class="count" id="count">{n} ไอคอน</span>
  <label class="search"><input type="search" id="q" placeholder="ค้นหาชื่อหรือ codepoint  ( / )" autocomplete="off" aria-label="ค้นหา"></label>
  <label class="size">ขนาด <input type="range" id="size" min="16" max="64" step="4" value="32"><output id="size-out">32px</output></label>
  <button type="button" id="theme" title="สลับธีมสว่าง/มืด" aria-label="สลับธีม">◐</button>
</header>
<main>
<ul class="grid" id="grid">
{chr(10).join(cards)}
</ul>
<p id="empty" hidden>ไม่พบไอคอนที่ตรงกับคำค้น</p>
</main>
<footer>
<h2>วิธีใช้</h2>
<pre><code>&lt;link rel="stylesheet" href="{esc(css_href)}"&gt;
&lt;span class="{sample}"&gt;&lt;/span&gt;</code></pre>
<p>คลิกรูปหรือชื่อเพื่อคัดลอกคลาส · คลิก codepoint เพื่อคัดลอกค่าที่ใช้ใน CSS (content: "\\e900")<br>
สร้างโดย Kanok จาก selection.json · ฟอนต์ {esc(stem)}.woff2?{esc(version)} — หน้านี้เขียนทับทุกครั้งที่นำฟอนต์ไปใช้ ห้ามแก้ด้วยมือ</p>
</footer>
<div id="toast" role="status" aria-live="polite"></div>
<script>
(() => {{
  const root = document.documentElement, $ = (id) => document.getElementById(id);
  const items = [...document.querySelectorAll('#grid li')];
  const store = {{
    get: (k) => {{ try {{ return localStorage.getItem('kanok-demo-' + k); }} catch {{ return null; }} }},
    set: (k, v) => {{ try {{ localStorage.setItem('kanok-demo-' + k, v); }} catch {{}} }}
  }};
  const dark = matchMedia('(prefers-color-scheme: dark)');
  const setTheme = (t) => {{ root.dataset.theme = t; }};
  setTheme(store.get('theme') || (dark.matches ? 'dark' : 'light'));
  $('theme').addEventListener('click', () => {{
    const t = root.dataset.theme === 'dark' ? 'light' : 'dark';
    setTheme(t); store.set('theme', t);
  }});
  const size = $('size');
  const setSize = (v) => {{ root.style.setProperty('--size', v + 'px'); $('size-out').value = v + 'px'; size.value = v; }};
  setSize(store.get('size') || size.value);
  size.addEventListener('input', () => {{ setSize(size.value); store.set('size', size.value); }});
  const prefix = {_js_prefix(p)};
  const q = $('q');
  const filter = () => {{
    let s = q.value.trim().toLowerCase().replace(/^[.]/, '').replace(/^\\\\/, '');
    if (s.startsWith(prefix)) s = s.slice(prefix.length);
    let shown = 0;
    for (const li of items) {{
      const hit = !s || li.dataset.k.includes(s);
      li.hidden = !hit;
      shown += hit;
    }}
    $('count').textContent = s ? `${{shown}} / ${{items.length}} ไอคอน` : `${{items.length}} ไอคอน`;
    $('empty').hidden = shown > 0;
  }};
  q.addEventListener('input', filter);
  addEventListener('keydown', (e) => {{
    if (e.key === '/' && document.activeElement !== q) {{ e.preventDefault(); q.focus(); q.select(); }}
    else if (e.key === 'Escape' && document.activeElement === q) {{ q.value = ''; filter(); }}
  }});
  let timer;
  const toast = (text) => {{
    const t = $('toast');
    t.textContent = text;
    t.classList.add('show');
    clearTimeout(timer);
    timer = setTimeout(() => t.classList.remove('show'), 1400);
  }};
  const copy = async (text) => {{
    try {{
      await navigator.clipboard.writeText(text);
    }} catch {{
      const ta = Object.assign(document.createElement('textarea'), {{value: text}});
      document.body.append(ta);
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }}
    toast('คัดลอก ' + text + ' แล้ว');
  }};
  $('grid').addEventListener('click', (e) => {{
    const b = e.target.closest('[data-copy]');
    if (b) copy(b.dataset.copy);
  }});
}})();
</script>
</body>
</html>
'''


def _breakable(name: str) -> str:
    """ให้ชื่อยาวขึ้นบรรทัดใหม่ที่ _ หรือ - แทนการตัดกลางคำ"""
    return re.sub(r'([_-])', r'\1<wbr>', html.escape(name))


def _js_prefix(text: str) -> str:
    """คำนำหน้าคลาสเป็นสตริง JavaScript (ตัดอักขระอื่นนอกจากชื่อคลาสทิ้ง กันหลุดออกจากสตริง)"""
    return "'" + re.sub(r'[^A-Za-z0-9_-]', '', text).lower() + "'"
