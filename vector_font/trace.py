"""แปลงภาพ (PNG/JPG/WebP หรือภาพจาก AI) เป็นรูปไอคอนสีเดียว

ขั้นตอน: เทพื้นโปร่งเป็นขาว → ขาวดำ (เกณฑ์อัตโนมัติแบบ Otsu หรือกำหนดเอง, พื้นเข้มกลับสีให้เอง)
→ ตัดขอบให้เหลือแต่รูป แล้ววางกลางกรอบจัตุรัสเว้นขอบแบบไอคอนในชุด → vtracer (MIT/Apache-2.0) โหมดขาวดำ
→ importer.svg_to_icon (รวมเป็นรูปทึบสีเดียว ย่อขยายเข้ากริด)

ภาพเป็นข้อมูลภายนอก: อ่านในหน่วยความจำ จำกัดขนาดไฟล์ และ Pillow ปฏิเสธภาพที่พิกเซลมากผิดปกติ (decompression bomb)
"""
from __future__ import annotations

import io
from dataclasses import dataclass

from PIL import Image, ImageOps

from .project import IconData

MAX_BYTES = 20 * 1024 * 1024
WORK = 512              # ความละเอียดที่ใช้ trace (พิกเซล)
MARGIN = 0.0625         # ขอบรอบรูป (สัดส่วนของกรอบ) — เท่ากับ 64/1024 แบบไอคอนส่วนใหญ่ในชุด
SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif'}
DETAIL = {               # ค่า vtracer: เศษเล็กที่ทิ้ง (พิกเซล), มุม (องศา), ความยาวช่วงสั้นสุด
    'smooth': {'filter_speckle': 10, 'corner_threshold': 75, 'length_threshold': 6.0},
    'normal': {'filter_speckle': 6, 'corner_threshold': 60, 'length_threshold': 4.0},
    'fine': {'filter_speckle': 2, 'corner_threshold': 45, 'length_threshold': 3.5},
}


@dataclass
class TraceOptions:
    threshold: int | None = None    # 1–254 หรือ None = อัตโนมัติ
    invert: bool | None = None      # None = อัตโนมัติ (พื้นเข้มจะกลับสีให้)
    detail: str = 'normal'
    fit: bool = True                # ตัดขอบแล้ววางกลางกรอบ


def load(data: bytes) -> Image.Image:
    """อ่านภาพเป็นระดับเทา พื้นโปร่งเป็นขาว"""
    if len(data) > MAX_BYTES:
        raise ValueError('ภาพใหญ่เกิน 20 MB')
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (OSError, Image.DecompressionBombError) as e:
        raise ValueError(f'อ่านภาพไม่ได้: {e}') from None
    img = ImageOps.exif_transpose(img)
    if img.mode in ('RGBA', 'LA', 'P', 'PA'):
        img = img.convert('RGBA')
        white = Image.new('RGBA', img.size, (255, 255, 255, 255))
        img = Image.alpha_composite(white, img)
    return img.convert('L')


def otsu(img: Image.Image) -> int:
    """เกณฑ์แบ่งเข้ม/สว่าง (ค่า ≤ เกณฑ์ = เข้ม) — หลายค่าให้ผลเท่ากัน (ภาพสองสีล้วน) เลือกค่ากลาง
    ไม่อย่างนั้นเกณฑ์จะติดสีเข้มพอดี เช่น ภาพสีเทาเข้ม 20 บนขาวได้เกณฑ์ 20"""
    hist = img.histogram()
    total = sum(hist)
    sum_all = sum(i * h for i, h in enumerate(hist))
    best, best_ts, w_b, sum_b = -1.0, [128], 0, 0
    for t in range(256):
        w_b += hist[t]
        sum_b += t * hist[t]
        if w_b == 0:
            continue
        w_f = total - w_b
        if w_f == 0:
            break
        m_b, m_f = sum_b / w_b, (sum_all - sum_b) / w_f
        between = w_b * w_f * (m_b - m_f) ** 2
        if between > best * (1 + 1e-9):
            best, best_ts = between, [t]
        elif between >= best * (1 - 1e-9):
            best_ts.append(t)
    return min(254, max(1, (best_ts[0] + best_ts[-1]) // 2))


def mask(img: Image.Image, opts: TraceOptions) -> Image.Image:
    """ภาพขาวดำ: รูป = ดำ (0) พื้น = ขาว (255) — ตัดขอบและวางกลางกรอบจัตุรัสถ้า opts.fit"""
    threshold = opts.threshold if opts.threshold is not None else otsu(img)
    bw = img.point(lambda v: 0 if v <= threshold else 255)
    invert = opts.invert
    if invert is None:          # พื้นเข้ม = ขอบภาพส่วนใหญ่เป็นสีดำ
        w, h = bw.size
        border = [bw.getpixel((x, y)) for x in range(0, w, max(1, w // 64)) for y in (0, h - 1)]
        border += [bw.getpixel((x, y)) for y in range(0, h, max(1, h // 64)) for x in (0, w - 1)]
        invert = sum(1 for v in border if v == 0) > len(border) / 2
    if invert:
        bw = ImageOps.invert(bw)
    if opts.fit:
        box = ImageOps.invert(bw).getbbox()
        if box is None:
            raise ValueError('ไม่มีรูปในภาพ (ลองเปลี่ยนเกณฑ์ขาวดำ หรือกลับสี)')
        bw = bw.crop(box)
        side = max(bw.size)
        canvas_side = round(side / (1 - 2 * MARGIN))
        canvas = Image.new('L', (canvas_side, canvas_side), 255)
        canvas.paste(bw, ((canvas_side - bw.width) // 2, (canvas_side - bw.height) // 2))
        bw = canvas
    if max(bw.size) != WORK:
        scale = WORK / max(bw.size)
        bw = bw.resize((max(1, round(bw.width * scale)), max(1, round(bw.height * scale))), Image.Resampling.LANCZOS)
        bw = bw.point(lambda v: 0 if v < 128 else 255)
    return bw


def trace_svg(bw: Image.Image, detail: str = 'normal') -> str:
    import vtracer          # ต้องมีใน venv (install.sh)
    cfg = vtracer.Config.bw()
    for key, value in DETAIL.get(detail, DETAIL['normal']).items():
        setattr(cfg, key, value)
    buf = io.BytesIO()
    bw.convert('RGB').save(buf, 'PNG')
    return cfg.convert_bytes(buf.getvalue())


def image_to_icon(data: bytes, name: str, height: float = 1024, source: str = '',
                  opts: TraceOptions | None = None) -> IconData:
    from .importer import svg_to_icon
    opts = opts or TraceOptions()
    svg = trace_svg(mask(load(data), opts), opts.detail)
    icon = svg_to_icon(svg, name, height, source)
    icon.warnings.insert(0, 'แปลงจากภาพ — ตรวจรูปก่อนใช้')
    return icon
