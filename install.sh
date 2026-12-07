#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_FILE="$SCRIPT_DIR/statusline.py"

TARGET_PATH="$HOME/.gemini/antigravity-cli/statusline.py"
SETTINGS_PATH="$HOME/.gemini/antigravity-cli/settings.json"
BIN_DIR="$HOME/.local/bin"
USE_MOVE=false
NO_CONFIG=false
NO_SHORTCUT=false
STACK_WITH_DEFAULT=false
TARGET_SET=false

usage() {
  cat <<'EOF'
Cài đặt nhanh statusline cho Antigravity CLI (agy).

Cách dùng:
  ./install.sh [đường_dẫn_đích] [tùy_chọn]

Tùy chọn:
  -t, --target <path>    Đường dẫn file (hoặc thư mục) đích
                         (mặc định: ~/.gemini/antigravity-cli/statusline.py)
      --move             Di chuyển (mv) file thay vì sao chép (cp)
      --settings <path>  Đường dẫn tới settings.json
                         (mặc định: ~/.gemini/antigravity-cli/settings.json)
      --bin-dir <dir>    Thư mục tạo lệnh tắt agy-pet (mặc định: ~/.local/bin)
      --no-shortcut      Không tạo lệnh tắt agy-pet
      --no-config        Chỉ cài file script, không chỉnh sửa settings.json
      --stack            Đặt stack_with_default = true trong settings.json
  -h, --help             Hiển thị hướng dẫn này

Ví dụ:
  ./install.sh
  ./install.sh ~/bin/agy-statusline.py
  ./install.sh ~/.gemini/antigravity-cli/ --move --stack
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    -h|--help)
      usage
      exit 0
      ;;
    -t|--target)
      if [[ $# -lt 2 ]]; then
        echo "Lỗi: Thiếu giá trị cho $1" >&2
        exit 1
      fi
      TARGET_PATH="$2"
      TARGET_SET=true
      shift 2
      ;;
    --move)
      USE_MOVE=true
      shift
      ;;
    --settings)
      if [[ $# -lt 2 ]]; then
        echo "Lỗi: Thiếu giá trị cho $1" >&2
        exit 1
      fi
      SETTINGS_PATH="$2"
      shift 2
      ;;
    --bin-dir)
      if [[ $# -lt 2 ]]; then
        echo "Lỗi: Thiếu giá trị cho $1" >&2
        exit 1
      fi
      BIN_DIR="$2"
      shift 2
      ;;
    --no-shortcut)
      NO_SHORTCUT=true
      shift
      ;;
    --no-config)
      NO_CONFIG=true
      shift
      ;;
    --stack)
      STACK_WITH_DEFAULT=true
      shift
      ;;
    -*)
      echo "Lỗi: Tùy chọn không hợp lệ '$1'. Dùng --help để xem hướng dẫn." >&2
      exit 1
      ;;
    *)
      if [[ "$TARGET_SET" == true ]]; then
        echo "Lỗi: Chỉ định dư tham số vị trí '$1'." >&2
        exit 1
      fi
      TARGET_PATH="$1"
      TARGET_SET=true
      shift
      ;;
  esac
done

if ! command -v python3 >/dev/null 2>&1; then
  echo "Lỗi: Không tìm thấy python3 trong PATH." >&2
  exit 1
fi

if [[ ! -f "$SOURCE_FILE" ]]; then
  echo "Lỗi: Không tìm thấy file nguồn '$SOURCE_FILE'." >&2
  exit 1
fi

# Mở rộng ~ nếu có và chuẩn hóa đường dẫn đích
TARGET_PATH="${TARGET_PATH/#\~/$HOME}"
SETTINGS_PATH="${SETTINGS_PATH/#\~/$HOME}"
BIN_DIR="${BIN_DIR/#\~/$HOME}"

if [[ "$TARGET_PATH" == */ ]] || [[ -d "$TARGET_PATH" ]]; then
  TARGET_PATH="${TARGET_PATH%/}/statusline.py"
fi

TARGET_PATH="$(python3 -c 'import os, sys; print(os.path.abspath(os.path.expanduser(sys.argv[1])))' "$TARGET_PATH")"
SETTINGS_PATH="$(python3 -c 'import os, sys; print(os.path.abspath(os.path.expanduser(sys.argv[1])))' "$SETTINGS_PATH")"
BIN_DIR="$(python3 -c 'import os, sys; print(os.path.abspath(os.path.expanduser(sys.argv[1])))' "$BIN_DIR")"

TARGET_DIR="$(dirname "$TARGET_PATH")"
mkdir -p "$TARGET_DIR"

SAME_FILE="$(python3 -c 'import os, sys; print("1" if os.path.exists(sys.argv[2]) and os.path.samefile(sys.argv[1], sys.argv[2]) else "0")' "$SOURCE_FILE" "$TARGET_PATH")"
if [[ "$SAME_FILE" == "1" ]]; then
  echo "File đích trùng với file nguồn, giữ nguyên tại: $TARGET_PATH"
elif [[ "$USE_MOVE" == true ]]; then
  mv -f "$SOURCE_FILE" "$TARGET_PATH"
else
  cp -f "$SOURCE_FILE" "$TARGET_PATH"
fi

chmod +x "$TARGET_PATH"

if [[ "$NO_CONFIG" == false ]]; then
  SETTINGS_DIR="$(dirname "$SETTINGS_PATH")"
  mkdir -p "$SETTINGS_DIR"

  python3 - "$SETTINGS_PATH" "$TARGET_PATH" "$STACK_WITH_DEFAULT" <<'PY'
import json
import os
import shutil
import sys

settings_path, target_path, stack_flag = sys.argv[1], sys.argv[2], sys.argv[3]
stack_bool = stack_flag.lower() == "true"

data = {}
if os.path.exists(settings_path):
    backup_path = settings_path + ".bak"
    shutil.copy2(settings_path, backup_path)
    with open(settings_path, "r", encoding="utf-8") as f:
        content = f.read().strip()
    if content:
        try:
            data = json.loads(content)
        except ValueError as exc:
            print(
                "Lỗi: File '{}' không phải JSON hợp lệ ({}). Đã giữ nguyên và tạo backup tại '{}'.".format(
                    settings_path, exc, backup_path
                ),
                file=sys.stderr,
            )
            sys.exit(1)
        if not isinstance(data, dict):
            print(
                "Lỗi: Nội dung '{}' phải là một JSON object.".format(settings_path),
                file=sys.stderr,
            )
            sys.exit(1)

data["statusLine"] = {
    "type": "command",
    "command": target_path,
    "enabled": True,
    "padding": 0,
    "stack_with_default": stack_bool,
}

with open(settings_path, "w", encoding="utf-8") as f:
    json.dump(data, f, indent=2, ensure_ascii=False)
    f.write("\n")
PY
fi

SHORTCUT_PATH=""
if [[ "$NO_SHORTCUT" == false ]]; then
  mkdir -p "$BIN_DIR"
  SHORTCUT_PATH="$BIN_DIR/agy-pet"
  printf -v QUOTED_TARGET '%q' "$TARGET_PATH"
  cat > "$SHORTCUT_PATH" <<EOF
#!/usr/bin/env bash
if [[ \$# -eq 0 ]]; then
  exec $QUOTED_TARGET --menu
fi
exec $QUOTED_TARGET "\$@"
EOF
  chmod +x "$SHORTCUT_PATH"
fi

echo "Cài đặt thành công!"
echo "  - Script: $TARGET_PATH"
if [[ "$NO_CONFIG" == false ]]; then
  echo "  - Cấu hình: $SETTINGS_PATH"
else
  echo "  - Cấu hình: bỏ qua (--no-config)"
fi
if [[ "$NO_SHORTCUT" == false ]]; then
  echo "  - Lệnh tắt: $SHORTCUT_PATH (gõ 'agy-pet' để mở menu, hoặc 'agy-pet pat' / 'agy-pet feed')"
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *)
      echo "Lưu ý: '$BIN_DIR' chưa có trong PATH. Thêm dòng sau vào ~/.bashrc hoặc ~/.zshrc:"
      echo "  export PATH=\"$BIN_DIR:\$PATH\""
      ;;
  esac
else
  echo "  - Lệnh tắt: bỏ qua (--no-shortcut)"
fi
echo "Mẹo: Trong phiên agy, chạy /statusline enable nếu cần bật hoặc làm mới statusline."
