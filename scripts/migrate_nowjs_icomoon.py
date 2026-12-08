"""ย้าย Now/css ของ adminframework มาใช้ Vector Font (รันครั้งเดียว)

  ~/.local/share/vector-font/venv/bin/python scripts/migrate_nowjs_icomoon.py <โฟลเดอร์ Now/css>
  bin/vector-font deploy <Now/css>/selection.json --css <Now/css>/fonts.css \
      --uses-css <Now/css>/components.css --uses-css <Now/css>/reset.css --yes

ซ้อมกับสำเนาแล้ว 2026-12-08: selector ที่กำหนดรูป 323 ตัวได้ผลเดิม, Chrome วาดทุกคลาสเหมือนเดิม 322/322 ช่อง

1. ชื่อเรียกแทนที่เคยเขียนมือใน fonts.css (.icon-contact:before, .icon-email:before { … }) → ชื่อที่สองใน selection.json
2. fonts.css = หัวไฟล์ + @import → ช่วง BEGIN/END (สร้างอัตโนมัติ) → กฎที่เขียนมือ (สไตล์ร่วม, selector อื่น, ไอคอนตัวอักษร)
3. .icon-mention { content: "\\e9xx" } (กฎเสีย ไม่มีที่ใช้) → .icon-mention:before { content: "@" } แบบไอคอนตัวอักษร
ไม่เขียนฟอนต์ — ให้ vector-font deploy ทำต่อ
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from vector_font import css  # noqa: E402
from vector_font.project import Project  # noqa: E402

root = Path(sys.argv[1])
project = Project.load(root / 'selection.json')
text = (root / 'fonts.css').read_text(encoding='utf-8')
by_code = {i.code: i for i in project.icons}
font_start = text.index('@font-face')
head = text[:font_start].rstrip() + '\n'

kept, aliases, dropped = [], [], 0
for m in re.finditer(r'([^{}]+)\{([^{}]*)\}', text[font_start:]):
    selector_text, body = m.group(1).strip(), m.group(2)
    if selector_text == '@font-face':
        continue
    selectors = [s.strip() for s in selector_text.split(',') if s.strip()]
    rule = css.Rule(selectors, (css._CONTENT.search(body).group(2) if css._CONTENT.search(body) else None))
    if selectors == ['.icon-mention']:
        kept.append('.icon-mention:before {\n  content: "@";\n  font-family: Arial !important;\n}')
        continue
    if rule.code is not None and rule.code in by_code:
        icon = by_code[rule.code]
        others = []
        for sel in selectors:
            name = css.class_of(sel, project.prefix)
            if name is None:
                others.append(sel)
            elif name not in icon.names:
                project.set_names(icon.code, icon.names + [name])
                aliases.append(f'{name} → {icon.name}')
        if others:
            kept.append(',\n'.join(others) + ' {' + body.rstrip() + '\n}')
        else:
            dropped += 1
        continue
    kept.append(m.group(0).strip())

begin, end = css.markers(project)
new = (head
       + '\n/* ไอคอน icomoon — ช่วง BEGIN/END สร้างโดย Vector Font (tools/vector) จาก selection.json ห้ามแก้ด้วยมือ\n'
       + '   เพิ่ม/แก้ไอคอนในโปรแกรม แล้วสั่ง "นำไปใช้กับโปรเจ็ค" (vector-font deploy) · กฎที่เขียนมืออยู่หลังช่วงนี้ */\n'
       + f'{begin}\n{end}\n\n'
       + '/* กฎที่เขียนมือ: สไตล์ร่วมของไอคอน, selector อื่นที่ใช้รูปในฟอนต์, ไอคอนตัวอักษร */\n'
       + '\n'.join(kept) + '\n')
project.save(root / 'selection.json')
(root / 'fonts.css').write_text(new, encoding='utf-8')
print(f'aliases {len(aliases)}: {", ".join(aliases)}')
print(f'rules: generated {dropped} dropped, hand-written {len(kept)} kept')
