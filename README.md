# Antigravity CLI Statusline (`statusline.py`)

Script hiển thị statusline 2 dòng (ANSI HUD) cho **Antigravity CLI (`agy`)**, cung cấp đầy đủ thông tin phiên làm việc theo thời gian thực và tự động phát hiện **model thực tế đang chạy** khi chọn chế độ **Orchestrator**.

## Ví dụ hiển thị

```text
◐ Orchestrator ▸ Gemini 4 Hydrogen (High) │ █░░░░░░░░░ 14% (84.6k/1.0M) ⚡25% │ $0.42 (+$0.05 sub) │ Q:94% (6d11h)
agy-config │ main*? │ 🐱(=｀ω´=)⚡ 🐶 🦆 │ PLAN │ T:1 A:2 │ SBX:OFF │ Pro v1.4.5
```

## Tính năng chính

### Dòng 1 — Trạng thái Agent, Model & Tài nguyên
- **Trạng thái agent (`agent_state`)**:
  - `●` (xanh lá): `idle`
  - `◐` (vàng): `thinking`, `working`, `running`, `streaming`
  - `⚙` (xanh lơ): `tool_use`, `executing`, `tool`
  - `○` (mờ): chưa xác định
- **Model & Orchestrator**: Hiển thị model đã chọn và model thực tế đang chạy (ví dụ `Orchestrator ▸ Gemini 4 Neon (Med)` hoặc `Orchestrator ▸ Gemini 4 Hydrogen (High)`).
- **Context Window**: Thanh tiến độ 10 ô (`█`/`░`) đổi màu theo mức sử dụng (`< 60%` xanh, `60–80%` vàng, `>= 80%` đỏ), phần trăm, tỷ lệ token (`used/max`) và tỷ lệ cache hit (`⚡XX%` khi `terminal_width >= 80`).
- **Chi phí (`cost`)**: Tổng chi phí USD trong phiên (`$0.42`), kèm chi phí subagent (`+$0.05 sub`) nếu có.
- **Quota (`quota`)**: Chọn bucket có `remaining_fraction` thấp nhất để hiển thị (`Q:94%`) cùng thời gian reset (`6d11h`, `3h20m`).
- **Lịch sử chuyển model**: Hiển thị `hist:...` khi phiên đã chuyển qua nhiều model và `terminal_width >= 95`.

### Dòng 2 — Workspace, Git & Môi trường
- **Workspace**: Tên thư mục làm việc hiện tại (`workspace.current_dir` hoặc `cwd`).
- **Git**: Nhánh hiện tại cùng ký hiệu thay đổi (`*` có chỉnh sửa/staged, `?` có file untracked), hỗ trợ cả repo mới `git init` chưa có commit.
- **Pet Squad**: Hiển thị đàn thú cưng (`cat`, `dog`, `duck`, `frog`, `ghost`) tự động đổi biểu cảm theo `agent_state`, context window (`>= 80%`) và phản hồi tương tác.
- **Chế độ (`cycle_mode`)**: Badge `PLAN`, `AUTO`, hoặc `ACCEPT-EDITS`.
- **Tasks & Artifacts**: Hiển thị `T:<n>` và `A:<n>` khi lớn hơn `0`.
- **Sandbox (`sandbox.enabled`)**: Hiển thị `SBX:ON` hoặc `SBX:OFF`.
- **Gói & Phiên bản**: Hiển thị `plan_tier` và `version` khi `terminal_width >= 95`.

### Co giãn theo độ rộng & An toàn khi chạy
- Tự động ẩn các thành phần ít ưu tiên hơn theo `terminal_width` (mặc định `100`, tối thiểu `40`) để không bị vỡ dòng.
- Bọc toàn bộ hàm `main()` bằng `try/except`: luôn trả về exit code `0` và in fallback `✦ Antigravity` nếu `stdin` rỗng hoặc JSON lỗi, tránh bị `agy` tự động tắt statusline sau các lần lỗi liên tiếp.

## Cách phát hiện model thực tế khi chọn Orchestrator

Khi chọn **Orchestrator**, JSON mà `agy` truyền vào `stdin` thường chỉ ghi tên cấu hình chung trong `model`, trong khi mô hình planner và executor lại thay đổi động trong cùng phiên. Script xử lý theo thứ tự ưu tiên sau:

1. Kiểm tra trực tiếp `model.active_model` hoặc `orchestrator.active_model` trong JSON `stdin` (nếu có).
2. Đọc ngược phần cuối file `transcript_path` (`transcript.jsonl`, tối đa 256 KiB; tự mở rộng lên 1 MiB nếu chưa thấy) để tìm bản ghi gần nhất có `"source": "MODEL"` và trường `"model"`.
3. Xử lý trạng thái hiển thị:
   - Nếu lượt `MODEL` gần nhất gọi tool `exit_plan_mode` và `agent_state` không phải `idle`: gắn thêm hậu tố `→Exec` (ví dụ `Orchestrator ▸ Gemini 4 Neon (Med)→Exec`).
   - Nếu phiên mới chưa có file transcript: hiển thị `Orchestrator (pending)`.
   - Nếu đang chọn model cụ thể nhưng model thực tế khác model đã chọn: hiển thị `<Selected> ▸ <Actual>`.

## Pet Squad & Tương tác

Statusline có sẵn 5 chú pet (`cat`, `dog`, `duck`, `frog`, `ghost`) tự động animation và đổi biểu cảm theo trạng thái làm việc của agent (`idle`, `working`, `tool_use`) cũng như khi context vượt `>= 80%`.

> **Lưu ý về thao tác click / dropdown tại statusline:** `agy` chạy `statusLine.command` theo dạng render một lần ra `stdout` và không hỗ trợ dropdown UI hay chuyển tiếp sự kiện click chuột từ thanh trạng thái về script. Thay vào đó, khi chạy `./install.sh`, bộ cài sẽ tạo sẵn lệnh tắt toàn cục **`agy-pet`** (tại `~/.local/bin/agy-pet`, trỏ thẳng tới file `statusline.py` đã cài). Chỉ cần gõ `agy-pet` để mở menu tương tác nhanh (hoặc gọi trực tiếp subcommand), trạng thái được lưu tại `~/.cache/agy-statusline-pet.json` (fallback `/tmp/agy-statusline-pet.json`) và pet trên statusline sẽ hiện bong bóng phản hồi (`♥`, `🐟`, `🦴`, `🧶`, ...) trong 20 giây:

```bash
agy-pet                # Mở menu tương tác [1..6] để vuốt ve, cho ăn, đổi pet...
agy-pet pat            # Vuốt ve pet (+10 mood, +5 XP)
agy-pet feed           # Cho pet ăn (+15 hunger, +5 mood)
agy-pet play           # Chơi cùng pet (+12 mood, +8 XP)
agy-pet next           # Đổi sang pet chính tiếp theo
agy-pet select dog     # Chọn pet chính (cat/dog/duck/frog/ghost)
agy-pet squad          # Bật/tắt bầy pet đi kèm
agy-pet status         # Xem chỉ số mood, hunger, XP
```

*(Các cờ dạng `--pat`, `--feed`, `--play`, `--next`, `--select`, `--squad`, `--pet-status`, `--menu` vẫn được hỗ trợ đầy đủ.)*

## Yêu cầu

- **Python 3.8+** (chỉ dùng thư viện chuẩn: `json`, `os`, `re`, `subprocess`, `sys`, `typing`).
- **`git`** (tùy chọn, dùng để lấy nhánh và trạng thái dirty với timeout 0.4s).

## Cài đặt

### Cài đặt nhanh (`install.sh`)

Chạy `install.sh` để cài `statusline.py` vào `~/.gemini/antigravity-cli/statusline.py`, tạo lệnh tắt `agy-pet` trong `~/.local/bin/agy-pet`, tự tạo backup `.bak` và cập nhật `~/.gemini/antigravity-cli/settings.json`:

```bash
chmod +x ./install.sh
./install.sh
```

Tùy chọn phổ biến:

```bash
./install.sh /duong/dan/tuy/chon/statusline.py   # Chỉ định đường dẫn đích tùy ý
./install.sh --move                              # Di chuyển (mv) file thay vì sao chép (cp)
./install.sh --bin-dir ~/bin                     # Đổi thư mục đặt lệnh tắt agy-pet
./install.sh --no-shortcut                       # Không tạo lệnh tắt agy-pet
./install.sh --stack                             # Đặt stack_with_default = true
./install.sh --no-config                         # Chỉ cài script, không sửa settings.json
```

### Cài đặt thủ công

1. Sao chép `statusline.py` đến vị trí mong muốn (ví dụ `~/.gemini/antigravity-cli/statusline.py`) và cấp quyền thực thi:

```bash
chmod +x ~/.gemini/antigravity-cli/statusline.py
```

2. Thêm cấu hình `statusLine` vào `~/.gemini/antigravity-cli/settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "~/.gemini/antigravity-cli/statusline.py",
    "enabled": true,
    "padding": 0,
    "stack_with_default": false
  }
}
```

3. Trong phiên làm việc `agy`, có thể dùng lệnh `/statusline` (ví dụ `/statusline enable` hoặc `/statusline delete`) để bật/tắt hoặc reset trạng thái nếu cần.

## Kiểm thử nhanh

Bạn có thể thử chạy thủ công bằng cách pipe một payload JSON mẫu vào `statusline.py`:

```bash
printf '%s' '{"cwd":"." ,"model":{"id":"Orchestrator","display_name":"Orchestrator"},"agent_state":"working","cycle_mode":"plan","context_window":{"context_window_size":1048576,"used_percentage":14.24},"cost":{"total_usd":0.42},"quota":{"gemini-weekly":{"remaining_fraction":0.9378,"reset_in_seconds":560580}},"terminal_width":115}' | ~/.gemini/antigravity-cli/statusline.py
```
