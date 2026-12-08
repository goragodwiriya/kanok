#!/bin/bash
# ติดตั้ง/อัปเดต Kanok จาก source (รันซ้ำได้) — ไม่ต้องใช้ sudo
# ต้องการแบบแพ็กเกจ: ดาวน์โหลด kanok_<รุ่น>_amd64.deb จากหน้า Releases แล้ว sudo apt install ./kanok_*.deb
set -euo pipefail

APP_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
SHARE="${XDG_DATA_HOME:-$HOME/.local/share}"
DATA="$SHARE/kanok"
VENV="$DATA/venv"

say() { printf '\033[1;36m==> %s\033[0m\n' "$*"; }

# ชื่อเดิมของโปรแกรม (vector-font): ย้าย venv มาใช้ต่อ ค่าตั้งอื่นโปรแกรมย้ายเองตอนเปิด
if [[ -d "$SHARE/vector-font/venv" && ! -e "$VENV" ]]; then
    mkdir -p "$DATA"
    mv "$SHARE/vector-font/venv" "$VENV"
fi
mkdir -p "$DATA"

# Python venv (เก็บนอกโฟลเดอร์โปรเจ็ค เผื่อโปรเจ็คอยู่บนดิสก์ที่ไม่รองรับ symlink/สิทธิ์ไฟล์)
say "Python packages → $VENV"
if command -v uv >/dev/null; then
    [[ -x "$VENV/bin/python" ]] || uv venv -q --python 3.12 "$VENV"
    VIRTUAL_ENV="$VENV" uv pip install -q -r "$APP_DIR/requirements.txt"
else
    [[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
    "$VENV/bin/python" -m pip install -q -r "$APP_DIR/requirements.txt"
fi

# Qt 6.5+ บน X11 ต้องใช้ libxcb-cursor0
LIBS="$(ldconfig -p)"   # เก็บไว้ก่อน (grep -q ปิด pipe เร็ว + pipefail = ผลลวง)
grep -q 'libxcb-cursor.so.0' <<<"$LIBS" || echo "!! ไม่พบ libxcb-cursor0 — ติดตั้ง: sudo apt install libxcb-cursor0"

# ไอคอน + เมนูโปรแกรม (ระดับผู้ใช้)
say "เมนูโปรแกรม"
PYTHONPATH="$APP_DIR" "$VENV/bin/python" -m kanok.desktop_entry

say "เสร็จแล้ว — เปิดจากเมนู \"Kanok\" หรือ $APP_DIR/bin/kanok · คำสั่งอื่น: $APP_DIR/bin/kanok --help"
