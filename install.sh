#!/bin/bash
# ติดตั้ง/อัปเดต Vector Font จาก source (รันซ้ำได้) — ไม่ต้องใช้ sudo
set -euo pipefail

APP_DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}/vector-font"
VENV="$DATA/venv"

say() { printf '\033[1;36m==> %s\033[0m\n' "$*"; }
mkdir -p "$DATA"

# Python venv (เก็บนอกโฟลเดอร์โปรเจ็ค เผื่อโปรเจ็คอยู่บนดิสก์ที่ไม่รองรับ symlink/สิทธิ์ไฟล์)
say "Python packages → $VENV"
if command -v uv >/dev/null; then
    [[ -x "$VENV/bin/python" ]] || uv venv -q --python 3.12 "$VENV"
    VIRTUAL_ENV="$VENV" uv pip install -q -r "$APP_DIR/requirements.txt"
else
    [[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
    "$VENV/bin/pip" install -q -r "$APP_DIR/requirements.txt"
fi

say "เสร็จแล้ว — ใช้คำสั่ง $APP_DIR/bin/vector-font"
