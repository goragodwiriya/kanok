# Vector Font

โปรแกรมสร้างและแก้ไขฟอนต์ไอคอน (Linux desktop) — ตัวแรกที่รองรับคือ icomoon ของ Now.js
<br><a href="README.md">English</a>

## หลักการ

- **ต้นฉบับมีที่เดียว** คือ `selection.json` รูปแบบ IcoMoon (ยังเปิดใน icomoon.io ได้)
  ฟอนต์และ CSS สร้างจากต้นฉบับเสมอ ไม่แก้ไฟล์ฟอนต์ตรง ๆ
- **ผลลัพธ์**: `fonts/<ชื่อ>.woff2` (เว็บ), `fonts/<ชื่อ>.ttf` (โปรแกรม/เซิร์ฟเวอร์), `<ชื่อ>.css`
  ไม่สร้าง EOT, SVG font, WOFF — ไม่รองรับเบราว์เซอร์รุ่นเก่า
- **CSS ที่สร้างมีแค่ @font-face กับ `.icon-ชื่อ:before`** กฎที่เขียนมือให้อยู่ไฟล์อื่น build ทับได้ทุกครั้ง
  ชื่อเรียกแทนเขียนคั่นด้วย `,` ในชื่อไอคอน (`contact, email`) แบบเดียวกับ IcoMoon
- **codepoint เดิมห้ามเปลี่ยน** ไอคอนใหม่ต่อท้าย และไม่เอา codepoint ที่ลบแล้วกลับมาใช้
- **build ซ้ำได้ไฟล์เดิมทุกไบต์** ค่า cache-bust ใน CSS (`?xxxxxxxx`) เปลี่ยนเฉพาะเมื่อฟอนต์เปลี่ยน
- **build เขียนลงโฟลเดอร์ output เท่านั้น** การนำไปใช้จริง (คัดลอกเข้า adminframework แล้ว
  `php install/cli-framework-sync.php --apply`) เป็นขั้นตอนแยก เพราะ sftp watcher อัปโหลดขึ้นเว็บจริงทันที

## ติดตั้ง

```bash
./install.sh    # venv ที่ ~/.local/share/vector-font/venv (ใช้ uv ถ้ามี) + เมนูโปรแกรม — รันซ้ำได้
```

ต้องการ Python 3.10+ และ libxcb-cursor0 (Qt บน X11) · `bin/vector-font` ใช้ venv นั้นถ้ามี
ไม่มีก็ใช้ python3 ของระบบ (คำสั่ง `add` และหน้าจอต้องใช้ venv) · ลบเมนูได้ที่
`~/.local/share/applications/vector-font.desktop`

## หน้าจอโปรแกรม

เปิดจากเมนู "Vector Font" หรือ `bin/vector-font-gui [selection.json]`

- **ตารางไอคอน** ค้นจากชื่อ แท็ก หรือ codepoint (`e967`, `\e967`) · เลือกหลายตัวได้
- **แผงรายละเอียด** รูปใหญ่พร้อมกรอบ em และเส้นฐาน, ตัวอย่าง 16/24/32/48px, แก้ชื่อคลาส
  (ชื่อแรก = ชื่อหลัก ที่เหลือ = ชื่อเรียกแทน) และแท็ก, คัดลอกคลาส/codepoint · codepoint แก้ไม่ได้
- **นำเข้า** Ctrl+I หรือลากไฟล์/โฟลเดอร์มาวาง — ฟอนต์และ selection.json ถามเรื่อง codepoint และ CSS สำหรับชื่อ
- **ลบ** Delete — เตือนถ้าสแกนแล้วพบที่ใช้ · ทุกการแก้ย้อนกลับได้ (Ctrl+Z / Ctrl+Shift+Z) และยังไม่ลงไฟล์จนกว่าจะบันทึก
- **สแกนการใช้งาน** F5 — ตัวเลขมุมขวาของแต่ละไอคอน (เหลือง = ไม่พบที่ใช้), กรอง "ไม่พบที่ใช้" / "มีที่ใช้",
  รายการไฟล์:บรรทัดในแผงขวา (ดับเบิลคลิกเปิดใน VS Code) และ "คลาสที่ไม่มีในชุด" ในเมนูเครื่องมือ
  - นับทั้งชื่อคลาสและ CSS ที่อ้าง codepoint ตรง ๆ (เช่น `[data-theme-state=light]:before`) ไม่นับกฎที่กำหนดรูป
    (`.icon-x:before`) และไม่นับหน้ารวมไอคอน (ไฟล์ที่อ้างเกิน 120 ชื่อ เช่น demo `Now/css/index.html`)
  - หาไม่เจอ: ชื่อที่ประกอบในโค้ด (`'icon-' + name`) และชื่อที่เก็บในฐานข้อมูล — ส่วนที่ประกอบครึ่งเดียว
    (`'icon-sex-' + x`) แสดงเป็น "อาจถูกใช้"
- **Build** Ctrl+B ลงโฟลเดอร์ผลลัพธ์ (ค่าเริ่มต้น `~/.local/share/vector-font/output/<ชื่อ>`) ·
  **ตรวจเทียบของเดิม** Ctrl+T · **preview ในเบราว์เซอร์** Ctrl+P
- **ตั้งค่าชุดไอคอน** Ctrl+, — font-family, คำนำหน้าคลาส, โฟลเดอร์ผลลัพธ์, ฟอนต์/CSS ที่ใช้เทียบ, โฟลเดอร์ที่สแกน
  ค่าเริ่มต้นเดาจากตำแหน่งไฟล์: selection.json ใน `Now/css` ใช้ `fonts/icomoon.ttf` + `fonts.css` เป็นตัวเทียบ
  และสแกนทั้ง `/mnt/Server/htdocs/now.js`

## คำสั่ง

```bash
N=/mnt/Server/htdocs/now.js/adminframework/Now/css

bin/vector-font info    $N/selection.json
bin/vector-font build   $N/selection.json -o output
bin/vector-font verify  $N/selection.json --ref-font $N/fonts/icomoon.ttf \
    --ref-css $N/fonts.css --uses-css $N/components.css --uses-css $N/reset.css -o output

# ชุดใหม่ + นำเข้า
bin/vector-font new     my.json --family my-icons --prefix mi-
bin/vector-font add     my.json icons/ pack.zip logo.svg -o my.json --preview my.html
bin/vector-font add     my.json glyphicons.ttf --names-css bootstrap.css --keep-codes -o my.json
bin/vector-font preview my.json -o my.html
```

`verify` build แล้วเทียบกับฟอนต์และ CSS ชุดเดิม: codepoint ครบ, ความกว้างตรง, รูปที่วาดออกมาที่ 256px
(ยอมให้ขอบเลื่อน 1px จากการปัดเศษ), คลาสใน CSS ชี้ codepoint เดิม และ CSS อื่นที่อ้าง codepoint ตรง ๆ
— มี error = ห้ามนำไปใช้ (exit 1)

### การนำเข้า (`add`)

| แหล่ง | สิ่งที่ทำ |
|---|---|
| SVG, โฟลเดอร์ (ทุกชั้น), zip | shape → path, ใส่ transform ลงพิกัด, เส้น (stroke) → รูปทึบ, evenodd → nonzero แล้วรวมเป็นสีเดียว: รูปสีขาวเจาะรู สีอื่นรวมกัน · ความสูง viewBox = ความสูงไอคอน · เตือนเมื่อมี text/รูปภาพ, หลายสี, โปร่งแสง |
| ฟอนต์ .ttf .otf .woff .woff2 | ใช้กรอบ em จากระยะในฟอนต์ ถ้ารูปส่วนใหญ่ไม่อยู่ในกรอบนั้นจะวางกรอบให้ครอบรูปจริง (`--ascent` กำหนดเองได้) · ข้ามอักขระควบคุมและรูปที่ไม่มีพื้นที่ · ชื่อไอคอนอ่านจาก CSS ที่มากับฟอนต์ด้วย `--names-css` |
| selection.json ชุดอื่น | ย่อขยายตาม height · ตรวจว่า path มีแต่อักขระของ path data |

- ไอคอนใหม่ได้ codepoint ต่อจากค่าสูงสุดที่เคยใช้ (จำไว้ใน selection.json คีย์ `vectorFont`) ไม่ใช้ของที่ลบไปแล้ว
  `--keep-codes` ใช้ codepoint จากต้นทางถ้าไม่ชน
- ชื่อซ้ำต่อท้าย `-2`, `-3` · แหล่งที่มาของแต่ละไอคอนเก็บไว้ที่ `vectorFont.source`
- `add` บันทึกลงไฟล์ใน `-o` เสมอ และไม่บันทึกถ้าผลมีปัญหา · ไฟล์ที่นำเข้าไม่ได้รายงานแยก (exit 1) โดยไม่หยุดไฟล์อื่น
- ไฟล์ที่นำเข้าถือเป็นข้อมูลภายนอก: ไม่อ่าน entity ภายนอกใน SVG, จำกัดขนาด 5 MB ต่อไฟล์, อ่าน zip ในหน่วยความจำ

## ทดสอบ

```bash
~/.local/share/vector-font/venv/bin/python -m unittest discover -s tests -t .
```

ชุด round-trip ใช้ icomoon ของ Now.js เป็นตัวเทียบ (ทั้ง build จาก selection.json และนำเข้าจาก icomoon.ttf)
และให้ Chrome โหลด WOFF2 จริง (ผ่าน OTS ของเบราว์เซอร์) — ไม่มีไฟล์, Chrome หรือ picosvg จะข้ามชุดนั้น

## ลำดับงาน

1. **Engine CLI + ตรวจ round-trip** — เสร็จ
2. **นำเข้า: SVG/โฟลเดอร์/zip, ไอคอนแบบเส้น, ฟอนต์ไอคอนอื่น, selection.json** — เสร็จ (ไม่รองรับ Fontello)
3. **หน้าจอ PySide6: Icon Manager + สแกนการใช้งาน (หลายชุดฟอนต์)** — เสร็จ
4. Glyph Editor
5. AI ผ่าน OpenRouter (ตั้งชื่อ/คำค้น → สร้างจากข้อความ → สร้างจากภาพ) ผลเป็นร่างเสมอ
