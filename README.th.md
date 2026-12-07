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

## คำสั่ง (ขั้นที่ 1: engine)

```bash
N=/mnt/Server/htdocs/now.js/adminframework/Now/css

bin/vector-font info   $N/selection.json
bin/vector-font build  $N/selection.json -o output
bin/vector-font verify $N/selection.json --ref-font $N/fonts/icomoon.ttf \
    --ref-css $N/fonts.css --uses-css $N/components.css --uses-css $N/reset.css -o output
```

`verify` build แล้วเทียบกับฟอนต์และ CSS ชุดเดิม: codepoint ครบ, ความกว้างตรง, รูปที่วาดออกมาที่ 256px
(ยอมให้ขอบเลื่อน 1px จากการปัดเศษ), คลาสใน CSS ชี้ codepoint เดิม และ CSS อื่นที่อ้าง codepoint ตรง ๆ
— มี error = ห้ามนำไปใช้ (exit 1)

ต้องการ Python 3.10+ กับ `requirements.txt` (`bin/vector-font` ใช้ venv ที่ `~/.local/share/vector-font/venv` ถ้ามี)

## ทดสอบ

```bash
python3 -m unittest discover -s tests -t .
```

ชุด round-trip ใช้ icomoon ของ Now.js เป็นตัวเทียบ และให้ Chrome โหลด WOFF2 จริง (ผ่าน OTS ของเบราว์เซอร์)
ไม่มีไฟล์หรือไม่มี Chrome จะข้ามชุดนั้น

## ลำดับงาน

1. **Engine CLI + ตรวจ round-trip** — เสร็จ
2. นำเข้า: SVG, ไอคอนแบบเส้น (แปลง stroke เป็นรูป), ฟอนต์ไอคอนอื่น, selection.json/Fontello
3. หน้าจอ PySide6: Icon Manager + สแกนการใช้งานในโปรเจ็ค (หลายชุดฟอนต์)
4. Glyph Editor
5. AI ผ่าน OpenRouter (ตั้งชื่อ/คำค้น → สร้างจากข้อความ → สร้างจากภาพ) ผลเป็นร่างเสมอ
