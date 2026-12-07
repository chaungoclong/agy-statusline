#!/usr/bin/env python3
"""Custom statusline script for Antigravity CLI (agy).

Reads session state JSON from stdin, resolves the actual underlying model from
transcript_path when Orchestrator (or dynamic routing) is active, and renders
a responsive 2-line ANSI HUD to stdout.
"""

import json
import os
import re
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")

RESET = "\x1b[0m"
BOLD = "\x1b[1m"
DIM = "\x1b[2m"
RED = "\x1b[31m"
GREEN = "\x1b[32m"
YELLOW = "\x1b[33m"
BLUE = "\x1b[34m"
MAGENTA = "\x1b[35m"
CYAN = "\x1b[36m"
WHITE = "\x1b[37m"
BRIGHT_BLACK = "\x1b[90m"
BRIGHT_CYAN = "\x1b[96m"
BRIGHT_MAGENTA = "\x1b[95m"
BRIGHT_YELLOW = "\x1b[93m"
BRIGHT_GREEN = "\x1b[92m"

PET_ORDER = ["cat", "dog", "duck", "frog", "ghost"]

PETS: Dict[str, Dict[str, Any]] = {
    "cat": {
        "name": "Mèo",
        "mini": "🐱",
        "color": BRIGHT_YELLOW,
        "idle": ["🐱(=^･ω･^=)", "🐱(=^･ｪ･^=)"],
        "working": ["🐱(=｀ω´=)⚡", "🐱(=^･ω･^=)✎"],
        "tool_use": ["🐱(=^･o･^=)⚙", "🐱(=｀･ω･´)🔧"],
        "stressed": ["🐱(=;ω;=)💦", "🐱(=✖ω✖=)💧"],
        "react": {
            "pat": "🐱(=^♥ω♥^=)♥",
            "feed": "🐱(=^･ω･^=)🐟",
            "play": "🐱(=^･∀･^=)🧶",
        },
    },
    "dog": {
        "name": "Cún",
        "mini": "🐶",
        "color": YELLOW,
        "idle": ["🐶(Uo･ｪ･oU)", "🐶(U･ω･U)"],
        "working": ["🐶(U`･ω･´U)⚡", "🐶(Uo･ω･oU)✎"],
        "tool_use": ["🐶(U･o･U)⚙", "🐶(U`･o･´U)🔧"],
        "stressed": ["🐶(U;ω;U)💦", "🐶(U´･_･`U)💧"],
        "react": {
            "pat": "🐶(U^♥ω♥^U)♥",
            "feed": "🐶(U^･ω･^U)🦴",
            "play": "🐶(U^∀^U)🎾",
        },
    },
    "duck": {
        "name": "Vịt",
        "mini": "🦆",
        "color": BRIGHT_CYAN,
        "idle": ["🦆(•ө•)", "🦆(･ө･)"],
        "working": ["🦆(•ө•)⚡", "🦆(｀ө´)✎"],
        "tool_use": ["🦆(•o•)⚙", "🦆(•ө•)🔧"],
        "stressed": ["🦆(;ө;)💦", "🦆(×ө×)💧"],
        "react": {
            "pat": "🦆(♥ө♥)♥",
            "feed": "🦆(•ө•)🍞",
            "play": "🦆(^ө^)🎵",
        },
    },
    "frog": {
        "name": "Ếch",
        "mini": "🐸",
        "color": BRIGHT_GREEN,
        "idle": ["🐸(•‿•)", "🐸(･‿･)"],
        "working": ["🐸(•̀ᴗ•́)⚡", "🐸(•‿•)✎"],
        "tool_use": ["🐸(•o•)⚙", "🐸(•̀o•́)🔧"],
        "stressed": ["🐸(;‿;)💦", "🐸(×_×)💧"],
        "react": {
            "pat": "🐸(♥‿♥)♥",
            "feed": "🐸(•‿•)🪰",
            "play": "🐸(^‿^)🎶",
        },
    },
    "ghost": {
        "name": "Bóng ma",
        "mini": "👻",
        "color": BRIGHT_MAGENTA,
        "idle": ["👻(・ω・)", "👻(・_・)"],
        "working": ["👻(・ω・)⚡", "👻(｀・ω・´)✎"],
        "tool_use": ["👻(・o・)⚙", "👻(・ω・)🔧"],
        "stressed": ["👻(;ω;)💦", "👻(×ω×)💧"],
        "react": {
            "pat": "👻(♥ω♥)♥",
            "feed": "👻(・ω・)🍬",
            "play": "👻(^ω^)✨",
        },
    },
}

DEFAULT_PET_STATE: Dict[str, Any] = {
    "active": "cat",
    "squad": True,
    "mood": 85,
    "hunger": 85,
    "xp": 0,
    "last_action": "",
    "last_action_ts": 0.0,
}

EFFORT_MAP = {
    "low": "Low",
    "med": "Med",
    "medium": "Med",
    "high": "High",
    "max": "Max",
}

SPECIAL_TOKENS = {
    "ai": "AI",
    "pro": "Pro",
    "flash": "Flash",
    "lite": "Lite",
    "claude": "Claude",
    "gpt": "GPT",
    "o1": "o1",
    "o3": "o3",
    "o4": "o4",
}


def visible_len(text: str) -> int:
    """Return display length excluding ANSI escape sequences."""
    return len(ANSI_RE.sub("", text))


def format_tokens(count: Optional[float]) -> str:
    """Format token count compactly (e.g. 88.2k, 1.0M)."""
    if count is None:
        return "0"
    n = float(count)
    if n >= 1_000_000:
        return "{:.1f}M".format(n / 1_000_000.0)
    if n >= 1_000:
        val = n / 1_000.0
        return "{:.0f}k".format(val) if val >= 100 else "{:.1f}k".format(val)
    return str(int(n))


def format_duration(seconds: Optional[float]) -> str:
    """Format reset duration compactly (e.g. 6d11h, 3h20m, 45m)."""
    if seconds is None:
        return ""
    sec = max(0, int(seconds))
    days = sec // 86400
    hours = (sec % 86400) // 3600
    mins = (sec % 3600) // 60
    if days > 0:
        return "{}d{}h".format(days, hours)
    if hours > 0:
        return "{}h{}m".format(hours, mins)
    return "{}m".format(max(1, mins)) if sec > 0 else "0m"


def format_model_name(raw_id: str) -> str:
    """Format raw model IDs cleanly (e.g. gemini-4-neon-medium -> Gemini 4 Neon (Med))."""
    cleaned = raw_id.strip()
    if not cleaned:
        return "Unknown"

    # If already formatted nicely with spaces/parentheses, normalize Medium -> Med
    if " " in cleaned and "-" not in cleaned:
        return re.sub(r"\((?:Medium|medium)\)", "(Med)", cleaned)

    parts = [p for p in re.split(r"[-_]+", cleaned) if p]
    effort_label = ""
    if parts and parts[-1].lower() in EFFORT_MAP:
        effort_label = EFFORT_MAP[parts.pop().lower()]

    formatted_parts = []
    for part in parts:
        low = part.lower()
        if low in SPECIAL_TOKENS:
            formatted_parts.append(SPECIAL_TOKENS[low])
        elif part.isdigit() or re.match(r"^\d+(\.\d+)?$", part):
            formatted_parts.append(part)
        else:
            formatted_parts.append(part.capitalize())

    base = " ".join(formatted_parts) if formatted_parts else cleaned
    if effort_label:
        return "{} ({})".format(base, effort_label)
    return base


def _normalize_model_cmp(name: str) -> str:
    """Normalize model display name for comparison."""
    s = name.lower()
    s = s.replace("medium", "med")
    return re.sub(r"[^a-z0-9]+", "", s)


def read_tail_lines(path: str, max_bytes: int = 262144) -> List[str]:
    """Read lines from the tail of a file efficiently without loading the whole file."""
    if not path or not os.path.isfile(path):
        return []
    try:
        size = os.path.getsize(path)
        if size <= 0:
            return []
        with open(path, "rb") as f:
            start = max(0, size - max_bytes)
            f.seek(start)
            chunk = f.read()
        text = chunk.decode("utf-8", errors="replace")
        lines = text.splitlines()
        if start > 0 and lines:
            # Drop potentially truncated first line after seeking mid-file.
            lines = lines[1:]
        return lines
    except OSError:
        return []


def _scan_transcript_for_model(
    transcript_path: str, agent_state: str
) -> Tuple[Optional[str], List[str], bool]:
    """Inspect transcript tail for latest model, seen models, and exit_plan_mode handoff."""
    if not transcript_path or not os.path.isfile(transcript_path):
        return None, [], False

    lines = read_tail_lines(transcript_path, max_bytes=262144)
    result = _parse_transcript_lines(lines, agent_state)
    if result[0] is not None:
        return result

    # Expand once to 1 MiB if no model entry appeared in the last 256 KiB.
    try:
        if os.path.getsize(transcript_path) > 262144:
            lines = read_tail_lines(transcript_path, max_bytes=1048576)
            return _parse_transcript_lines(lines, agent_state)
    except OSError:
        pass
    return None, [], False


def _parse_transcript_lines(
    lines: List[str], agent_state: str
) -> Tuple[Optional[str], List[str], bool]:
    """Scan transcript JSONL lines in reverse for model metadata."""
    latest_model_entry: Optional[str] = None
    fallback_model_entry: Optional[str] = None
    latest_is_model_source = False
    handoff_pending = False
    checked_latest_model_tools = False
    seen_rev: List[str] = []

    for line in reversed(lines):
        stripped = line.strip()
        if not stripped or '"model"' not in stripped:
            continue
        try:
            obj = json.loads(stripped)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue

        raw_model = obj.get("model")
        if not isinstance(raw_model, str) or not raw_model.strip():
            continue

        raw_model = raw_model.strip()
        source = str(obj.get("source") or "").upper()

        if raw_model not in seen_rev:
            seen_rev.append(raw_model)

        if source == "MODEL":
            if latest_model_entry is None:
                latest_model_entry = raw_model
                latest_is_model_source = True
            if not checked_latest_model_tools:
                checked_latest_model_tools = True
                tool_calls = obj.get("tool_calls")
                if isinstance(tool_calls, list) and agent_state not in ("", "idle"):
                    for tc in tool_calls:
                        if isinstance(tc, dict) and tc.get("name") == "exit_plan_mode":
                            handoff_pending = True
                            break
        elif fallback_model_entry is None:
            fallback_model_entry = raw_model

    chosen = latest_model_entry if latest_is_model_source else fallback_model_entry
    seen_models = list(reversed(seen_rev))
    return chosen, seen_models, handoff_pending


def resolve_transcript_candidates(data: Dict[str, Any]) -> List[str]:
    """Return ordered, deduplicated candidate transcript paths for the session."""
    candidates: List[str] = []

    def add_path(p: str) -> None:
        if not p:
            return
        expanded = os.path.expanduser(p.strip())
        if expanded and expanded not in candidates:
            candidates.append(expanded)

    def add_transcript_variants(base_path: str) -> None:
        expanded = os.path.expanduser(base_path.strip())
        if not expanded:
            return
        add_path(expanded)
        parent = os.path.dirname(expanded)
        if parent:
            add_path(os.path.join(parent, ".system_generated", "logs", "transcript.jsonl"))

    raw_tp = str(data.get("transcript_path") or "").strip()
    if raw_tp:
        expanded_tp = os.path.expanduser(raw_tp)
        add_transcript_variants(expanded_tp)
        if "/.gemini/antigravity/" in expanded_tp:
            cli_tp = expanded_tp.replace(
                "/.gemini/antigravity/", "/.gemini/antigravity-cli/", 1
            )
            add_transcript_variants(cli_tp)

    for id_key in ("conversation_id", "session_id"):
        cid = str(data.get(id_key) or "").strip()
        if not cid:
            continue
        for root in ("~/.gemini/antigravity-cli/brain", "~/.gemini/antigravity/brain"):
            add_path(
                os.path.join(root, cid, ".system_generated", "logs", "transcript.jsonl")
            )
            add_path(os.path.join(root, cid, "transcript.jsonl"))

    return candidates


def resolve_model_info(data: Dict[str, Any]) -> Tuple[str, Optional[str], List[str]]:
    """Resolve selected model label and actual active model from payload or transcript."""
    model_field = data.get("model")
    selected_name = ""
    selected_effort = ""
    direct_active = ""

    if isinstance(model_field, dict):
        selected_name = str(
            model_field.get("display_name") or model_field.get("id") or ""
        ).strip()
        selected_effort = str(model_field.get("effort") or "").strip()
        direct_active = str(model_field.get("active_model") or "").strip()
    elif isinstance(model_field, str):
        selected_name = model_field.strip()

    orch_field = data.get("orchestrator")
    if not direct_active and isinstance(orch_field, dict):
        direct_active = str(orch_field.get("active_model") or "").strip()

    agent_state = str(data.get("agent_state") or "").strip().lower()
    transcript_model: Optional[str] = None
    seen_models: List[str] = []
    handoff_pending = False

    for candidate in resolve_transcript_candidates(data):
        if not os.path.isfile(candidate):
            continue
        found_model, found_seen, found_handoff = _scan_transcript_for_model(
            candidate, agent_state
        )
        if found_model:
            transcript_model = found_model
            seen_models = found_seen
            handoff_pending = found_handoff
            break

    actual_raw = direct_active or transcript_model
    actual_fmt = format_model_name(actual_raw) if actual_raw else ""

    if not selected_name:
        selected_name = "No Model"

    if selected_effort and selected_effort.lower() not in selected_name.lower():
        eff_fmt = EFFORT_MAP.get(selected_effort.lower(), selected_effort.capitalize())
        selected_display = "{} ({})".format(selected_name, eff_fmt)
    else:
        selected_display = selected_name

    is_orchestrator = "orchestrator" in selected_name.lower()

    if is_orchestrator:
        if actual_fmt:
            suffix = "→Exec" if handoff_pending else ""
            label = "Orchestrator ▸ {}{}".format(actual_fmt, suffix)
        else:
            label = "Orchestrator (pending)"
    elif actual_fmt and _normalize_model_cmp(actual_fmt) != _normalize_model_cmp(
        selected_display
    ):
        label = "{} ▸ {}".format(selected_display, actual_fmt)
    else:
        label = selected_display

    return label, actual_fmt or None, seen_models


def render_state_icon(agent_state: str) -> str:
    """Render colored icon for agent_state."""
    st = agent_state.strip().lower()
    if st == "idle":
        return GREEN + "●" + RESET
    if st in ("thinking", "working", "running", "streaming"):
        return YELLOW + "◐" + RESET
    if st in ("tool_use", "executing", "tool"):
        return CYAN + "⚙" + RESET
    return DIM + "○" + RESET


def render_context_segment(
    ctx: Dict[str, Any], show_cache: bool = True
) -> Optional[str]:
    """Render context window progress bar, percentage, token ratio, and cache rate."""
    if not isinstance(ctx, dict) or not ctx:
        return None

    max_tokens = ctx.get("context_window_size")
    used_pct = ctx.get("used_percentage")

    current_usage = ctx.get("current_usage")
    used_tokens: Optional[float] = None
    cache_rate_str = ""

    if isinstance(current_usage, dict) and current_usage:
        inp = float(current_usage.get("input_tokens") or 0)
        out = float(current_usage.get("output_tokens") or 0)
        c_create = float(current_usage.get("cache_creation_input_tokens") or 0)
        c_read = float(current_usage.get("cache_read_input_tokens") or 0)
        used_tokens = inp + out + c_create + c_read
        total_in = inp + c_create + c_read
        if show_cache and c_read > 0 and total_in > 0:
            cache_pct = int(round((c_read / total_in) * 100.0))
            cache_rate_str = " {}⚡{}%{}".format(CYAN, cache_pct, RESET)
    elif used_pct is not None and max_tokens:
        used_tokens = (float(used_pct) / 100.0) * float(max_tokens)
    elif ctx.get("total_input_tokens") is not None:
        used_tokens = float(ctx.get("total_input_tokens") or 0) + float(
            ctx.get("total_output_tokens") or 0
        )

    if used_pct is None and used_tokens is not None and max_tokens:
        used_pct = (used_tokens / float(max_tokens)) * 100.0

    pct = float(used_pct or 0.0)
    pct_clamped = max(0.0, min(100.0, pct))
    filled = int(round((pct_clamped / 100.0) * 10))
    bar_str = ("█" * filled) + ("░" * (10 - filled))

    if pct_clamped >= 80.0:
        color = RED
    elif pct_clamped >= 60.0:
        color = YELLOW
    else:
        color = GREEN

    ratio = ""
    if max_tokens and used_tokens is not None:
        ratio = " {}({}/{}){}".format(
            DIM, format_tokens(used_tokens), format_tokens(max_tokens), RESET
        )

    return "{}{}{} {}{:.0f}%{}{}{}".format(
        color, bar_str, RESET, color, pct_clamped, RESET, ratio, cache_rate_str
    )


def render_cost_segment(cost: Dict[str, Any]) -> Optional[str]:
    """Render session cost segment."""
    if not isinstance(cost, dict) or cost.get("total_usd") is None:
        return None
    total = float(cost.get("total_usd") or 0.0)
    sub = float(cost.get("subagent_usd") or 0.0)
    est = "~" if cost.get("estimated") else ""
    base = "{}{}${:.2f}{}".format(YELLOW, est, total, RESET)
    if sub > 0:
        base += " {}(+${:.2f} sub){}".format(DIM, sub, RESET)
    return base


def render_quota_segment(quota: Dict[str, Any]) -> Optional[str]:
    """Render lowest remaining quota bucket and reset countdown."""
    if not isinstance(quota, dict) or not quota:
        return None

    lowest_frac: Optional[float] = None
    lowest_reset: Optional[float] = None

    for bucket in quota.values():
        if not isinstance(bucket, dict):
            continue
        frac = bucket.get("remaining_fraction")
        if frac is None:
            continue
        fval = float(frac)
        if lowest_frac is None or fval < lowest_frac:
            lowest_frac = fval
            lowest_reset = bucket.get("reset_in_seconds")

    if lowest_frac is None:
        return None

    pct = max(0, min(100, int(round(lowest_frac * 100.0))))
    color = GREEN if pct >= 50 else (YELLOW if pct >= 20 else RED)
    reset_str = format_duration(lowest_reset)
    if reset_str:
        return "{}Q:{}%{} {}({}){}".format(color, pct, RESET, DIM, reset_str, RESET)
    return "{}Q:{}%{}".format(color, pct, RESET)


def get_git_status(cwd: str, vcs: Any) -> Optional[str]:
    """Get git branch and dirty markers quickly."""
    if not cwd or not os.path.isdir(cwd):
        return None
    is_git = isinstance(vcs, dict) and str(vcs.get("type") or "").lower() == "git"
    if not is_git and not os.path.exists(os.path.join(cwd, ".git")):
        return None

    try:
        proc = subprocess.run(
            ["git", "-C", cwd, "status", "--porcelain", "--branch"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=0.4,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout:
            return None
        lines = proc.stdout.splitlines()
        branch_line = lines[0] if lines else ""
        branch = ""
        if branch_line.startswith("## "):
            raw_branch = branch_line[3:].strip()
            if raw_branch.startswith("No commits yet on "):
                branch = raw_branch[len("No commits yet on ") :].split(" ", 1)[0]
            elif "..." in raw_branch:
                branch = raw_branch.split("...", 1)[0]
            elif " " in raw_branch:
                branch = raw_branch.split(" ", 1)[0]
            else:
                branch = raw_branch
        if not branch or branch == "HEAD":
            branch = "detached"

        dirty = False
        untracked = False
        for entry in lines[1:]:
            if entry.startswith("??"):
                untracked = True
            elif entry.strip():
                dirty = True
            if dirty and untracked:
                break

        markers = ("*" if dirty else "") + ("?" if untracked else "")
        marker_col = YELLOW + markers + RESET if markers else ""
        return "{}{}{}{}".format(BLUE, branch, RESET, marker_col)
    except (OSError, subprocess.SubprocessError):
        return None


def render_cycle_mode(cycle_mode: Any) -> Optional[str]:
    """Render cycle_mode badge if active."""
    if not cycle_mode:
        return None
    mode = str(cycle_mode).strip().lower()
    if not mode:
        return None
    if mode == "plan":
        return "{}{}PLAN{}".format(BOLD, CYAN, RESET)
    if mode == "auto":
        return "{}{}AUTO{}".format(BOLD, GREEN, RESET)
    if mode == "accept-edits":
        return "{}{}ACCEPT-EDITS{}".format(BOLD, YELLOW, RESET)
    return "{}{}{}".format(BOLD, mode.upper(), RESET)


def join_fitting(
    required_parts: List[str],
    optional_parts: List[Tuple[int, str]],
    max_width: int,
) -> str:
    """Join required and priority-sorted optional segments within max_width."""
    sep = " {}│{} ".format(BRIGHT_BLACK, RESET)
    parts = list(required_parts)

    # Sort optional parts by ascending priority number (lower = higher priority)
    for _, seg in sorted(optional_parts, key=lambda x: x[0]):
        candidate = sep.join(parts + [seg])
        if visible_len(candidate) <= max_width:
            parts.append(seg)

    line = sep.join(parts)
    if visible_len(line) > max_width and len(parts) > 1:
        # Trim trailing parts if even required parts exceed max_width
        while len(parts) > 1 and visible_len(sep.join(parts)) > max_width:
            parts.pop()
        line = sep.join(parts)
    return line


def get_pet_state_path() -> str:
    """Return path to persistent pet state JSON file."""
    override = os.environ.get("AGY_PET_STATE", "").strip()
    if override:
        return os.path.expanduser(override)
    cache_dir = os.path.expanduser("~/.cache")
    if os.path.isdir(cache_dir) or os.access(os.path.expanduser("~"), os.W_OK):
        return os.path.join(cache_dir, "agy-statusline-pet.json")
    return "/tmp/agy-statusline-pet.json"


def load_pet_state() -> Dict[str, Any]:
    """Load persistent pet state safely, returning defaults on missing/corrupt files."""
    state = dict(DEFAULT_PET_STATE)
    path = get_pet_state_path()
    if not os.path.isfile(path):
        return state
    try:
        with open(path, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            state.update(loaded)
    except (OSError, ValueError):
        pass
    if state.get("active") not in PETS:
        state["active"] = "cat"
    return state


def save_pet_state(state: Dict[str, Any]) -> None:
    """Persist pet state to disk with /tmp fallback if cache directory fails."""
    paths = [get_pet_state_path()]
    if not os.environ.get("AGY_PET_STATE") and paths[0] != "/tmp/agy-statusline-pet.json":
        paths.append("/tmp/agy-statusline-pet.json")
    for path in paths:
        try:
            parent = os.path.dirname(path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(state, f, indent=2, ensure_ascii=False)
            return
        except OSError:
            continue


def render_pet_segment(agent_state: str, ctx_pct: float, wide: bool) -> str:
    """Render animated lead pet + companion squad based on state and recent interaction."""
    state = load_pet_state()
    active_key = str(state.get("active") or "cat")
    pet = PETS.get(active_key, PETS["cat"])

    now = time.time()
    last_action = str(state.get("last_action") or "")
    last_ts = float(state.get("last_action_ts") or 0.0)
    is_reacting = last_action in pet["react"] and (now - last_ts) <= 20.0

    tick = int(now // 2)
    st = agent_state.strip().lower()

    if is_reacting:
        lead_sprite = pet["react"][last_action]
        col = BRIGHT_MAGENTA
    else:
        if ctx_pct >= 80.0:
            frames = pet["stressed"]
            col = RED
        elif st in ("tool_use", "executing", "tool"):
            frames = pet["tool_use"]
            col = CYAN
        elif st in ("thinking", "working", "running", "streaming"):
            frames = pet["working"]
            col = pet["color"]
        else:
            frames = pet["idle"]
            col = pet["color"]
        lead_sprite = frames[tick % len(frames)]

    text = "{}{}{}".format(col, lead_sprite, RESET)

    if state.get("squad", True):
        others = [k for k in PET_ORDER if k != active_key]
        companion_count = 2 if wide else 1
        companions = [PETS[k]["mini"] for k in others[:companion_count]]
        if companions:
            text += " " + " ".join(companions)

    return text


def _apply_pet_action(
    action: str, arg: Optional[str] = None
) -> Tuple[int, str]:
    """Apply a pet interaction action and return (exit_code, message)."""
    state = load_pet_state()
    active_key = str(state.get("active") or "cat")
    pet = PETS.get(active_key, PETS["cat"])

    if action == "pat":
        state["mood"] = min(100, int(state.get("mood", 85)) + 10)
        state["xp"] = int(state.get("xp", 0)) + 5
        state["last_action"] = "pat"
        state["last_action_ts"] = time.time()
        save_pet_state(state)
        return (
            0,
            "{} Bạn đã vuốt ve {}! (Mood: {}/100, XP: {})".format(
                pet["react"]["pat"], pet["name"], state["mood"], state["xp"]
            ),
        )

    if action == "feed":
        state["hunger"] = min(100, int(state.get("hunger", 85)) + 15)
        state["mood"] = min(100, int(state.get("mood", 85)) + 5)
        state["xp"] = int(state.get("xp", 0)) + 5
        state["last_action"] = "feed"
        state["last_action_ts"] = time.time()
        save_pet_state(state)
        return (
            0,
            "{} Bạn đã cho {} ăn! (Hunger: {}/100, Mood: {}/100, XP: {})".format(
                pet["react"]["feed"],
                pet["name"],
                state["hunger"],
                state["mood"],
                state["xp"],
            ),
        )

    if action == "play":
        state["mood"] = min(100, int(state.get("mood", 85)) + 12)
        state["hunger"] = max(0, int(state.get("hunger", 85)) - 5)
        state["xp"] = int(state.get("xp", 0)) + 8
        state["last_action"] = "play"
        state["last_action_ts"] = time.time()
        save_pet_state(state)
        return (
            0,
            "{} Bạn đã chơi cùng {}! (Mood: {}/100, Hunger: {}/100, XP: {})".format(
                pet["react"]["play"],
                pet["name"],
                state["mood"],
                state["hunger"],
                state["xp"],
            ),
        )

    if action == "next":
        idx = (PET_ORDER.index(active_key) + 1) % len(PET_ORDER)
        new_key = PET_ORDER[idx]
        state["active"] = new_key
        state["last_action"] = "pat"
        state["last_action_ts"] = time.time()
        save_pet_state(state)
        new_pet = PETS[new_key]
        return (
            0,
            "{} Đã đổi pet chính sang {} ({})!".format(
                new_pet["idle"][0], new_pet["name"], new_key
            ),
        )

    if action == "select":
        if not arg:
            return 1, "Vui lòng chọn tên pet: {}".format(", ".join(PET_ORDER))
        target = arg.strip().lower()
        if target not in PETS:
            return (
                1,
                "Không tìm thấy pet '{}'. Các pet hợp lệ: {}".format(
                    target, ", ".join(PET_ORDER)
                ),
            )
        state["active"] = target
        state["last_action"] = "pat"
        state["last_action_ts"] = time.time()
        save_pet_state(state)
        new_pet = PETS[target]
        return (
            0,
            "{} Đã chọn {} ({}) làm pet chính!".format(
                new_pet["idle"][0], new_pet["name"], target
            ),
        )

    if action == "squad":
        state["squad"] = not bool(state.get("squad", True))
        save_pet_state(state)
        status_str = "BẬT" if state["squad"] else "TẮT"
        return 0, "{} Chế độ đi theo bầy (squad): {}".format(pet["mini"], status_str)

    squad_str = "BẬT" if state.get("squad", True) else "TẮT"
    return (
        0,
        "{} Pet chính: {} ({}) | Squad: {} | Mood: {}/100 | Hunger: {}/100 | XP: {}".format(
            pet["idle"][0],
            pet["name"],
            active_key,
            squad_str,
            state.get("mood", 85),
            state.get("hunger", 85),
            state.get("xp", 0),
        ),
    )


def run_pet_menu() -> int:
    """Run an interactive terminal menu to interact with the statusline Pet Squad."""
    menu_actions = {
        "1": "pat",
        "2": "feed",
        "3": "play",
        "4": "next",
        "5": "squad",
    }
    while True:
        state = load_pet_state()
        active_key = str(state.get("active") or "cat")
        pet = PETS.get(active_key, PETS["cat"])
        squad_str = "BẬT" if state.get("squad", True) else "TẮT"
        print(
            "\n{} {} ({}) | Squad: {} | Mood: {}/100 | Hunger: {}/100 | XP: {}".format(
                pet["idle"][0],
                pet["name"],
                active_key,
                squad_str,
                state.get("mood", 85),
                state.get("hunger", 85),
                state.get("xp", 0),
            )
        )
        print(
            "  [1] ♥ Vuốt ve   [2] 🐟 Cho ăn   [3] 🧶 Chơi cùng\n"
            "  [4] 🔄 Đổi pet  [5] 🐾 Squad    [6] 🎯 Chọn pet   [q] Thoát"
        )
        try:
            choice = input("Chọn thao tác: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0

        if choice in ("", "q", "quit", "exit"):
            return 0

        if choice in menu_actions:
            _, msg = _apply_pet_action(menu_actions[choice])
            print(msg)
        elif choice == "6":
            try:
                target = input("Nhập tên pet ({}): ".format("/".join(PET_ORDER))).strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            _, msg = _apply_pet_action("select", target)
            print(msg)
        else:
            print("Lựa chọn không hợp lệ '{}'. Nhập 1-6 hoặc q để thoát.".format(choice))


def handle_pet_cli(argv: List[str]) -> Optional[int]:
    """Handle interactive CLI subcommands and flags for Pet Squad."""
    if len(argv) <= 1:
        return None

    cmd = argv[1].strip().lower()

    if cmd in ("help", "--pet-help", "-h", "--help"):
        print(
            "Tương tác Pet Squad (dùng `agy-pet` hoặc `statusline.py`):\n"
            "  agy-pet               Mở menu tương tác nhanh\n"
            "  pat / --pat           Vuốt ve pet (+10 mood, +5 XP)\n"
            "  feed / --feed         Cho pet ăn (+15 hunger, +5 mood, +5 XP)\n"
            "  play / --play         Chơi cùng pet (+12 mood, -5 hunger, +8 XP)\n"
            "  next / --next         Đổi sang pet tiếp theo\n"
            "  select / --select <tên>  Chọn pet ({})\n"
            "  squad / --squad       Bật/tắt chế độ đi theo bầy (squad)\n"
            "  status / --pet-status Xem trạng thái pet hiện tại\n"
            "  menu / --menu         Mở menu tương tác".format(", ".join(PET_ORDER))
        )
        return 0

    if cmd in ("menu", "--menu"):
        return run_pet_menu()

    cmd_map = {
        "pat": "pat",
        "--pat": "pat",
        "feed": "feed",
        "--feed": "feed",
        "play": "play",
        "--play": "play",
        "next": "next",
        "--next": "next",
        "squad": "squad",
        "--squad": "squad",
        "status": "status",
        "--pet-status": "status",
    }
    if cmd in cmd_map:
        rc, msg = _apply_pet_action(cmd_map[cmd])
        print(msg)
        return rc

    if cmd in ("select", "--select"):
        arg = argv[2] if len(argv) >= 3 else None
        rc, msg = _apply_pet_action("select", arg)
        print(msg)
        return rc

    print("Tham số không hợp lệ '{}'. Dùng `agy-pet help` hoặc `--pet-help` để xem hướng dẫn.".format(argv[1]))
    return 1


def _extract_context_pct(ctx: Any) -> float:
    """Compute context usage percentage cleanly for pet stress detection."""
    if not isinstance(ctx, dict) or not ctx:
        return 0.0
    if ctx.get("used_percentage") is not None:
        return float(ctx.get("used_percentage") or 0.0)
    max_tokens = ctx.get("context_window_size")
    current_usage = ctx.get("current_usage")
    if max_tokens and isinstance(current_usage, dict) and current_usage:
        used = (
            float(current_usage.get("input_tokens") or 0)
            + float(current_usage.get("output_tokens") or 0)
            + float(current_usage.get("cache_creation_input_tokens") or 0)
            + float(current_usage.get("cache_read_input_tokens") or 0)
        )
        return (used / float(max_tokens)) * 100.0
    return 0.0


def build_statusline(data: Dict[str, Any]) -> str:
    """Build 2-line ANSI statusline string from session JSON payload."""
    term_width = int(data.get("terminal_width") or 100)
    term_width = max(40, term_width)
    wide = term_width >= 95
    medium_width = term_width >= 80

    # --- Line 1 ---
    agent_state = str(data.get("agent_state") or "")
    state_icon = render_state_icon(agent_state)
    model_label, _, seen_models = resolve_model_info(data)

    # Highlight Orchestrator prefix vs actual model if arrow present
    if " ▸ " in model_label:
        left, right = model_label.split(" ▸ ", 1)
        model_seg = "{} {}{}{} {}▸{} {}{}{}".format(
            state_icon,
            BRIGHT_MAGENTA,
            left,
            RESET,
            DIM,
            RESET,
            BOLD + BRIGHT_CYAN,
            right,
            RESET,
        )
    else:
        model_seg = "{} {}{}{}".format(
            state_icon, BOLD + BRIGHT_MAGENTA, model_label, RESET
        )

    line1_req = [model_seg]
    line1_opt: List[Tuple[int, str]] = []

    ctx_data = data.get("context_window") or {}
    ctx_pct = _extract_context_pct(ctx_data)
    ctx_seg = render_context_segment(ctx_data, show_cache=medium_width)
    if ctx_seg:
        line1_opt.append((1, ctx_seg))

    cost_seg = render_cost_segment(data.get("cost") or {})
    if cost_seg:
        line1_opt.append((2, cost_seg))

    quota_seg = render_quota_segment(data.get("quota") or {})
    if quota_seg:
        line1_opt.append((3, quota_seg))

    if len(seen_models) > 1 and wide:
        trail = "→".join(format_model_name(m).split(" (")[0] for m in seen_models[-2:])
        line1_opt.append((4, "{}hist:{}{}".format(DIM, trail, RESET)))

    line1 = join_fitting(line1_req, line1_opt, term_width)

    # --- Line 2 ---
    ws = data.get("workspace")
    current_dir = ""
    if isinstance(ws, dict):
        current_dir = str(ws.get("current_dir") or ws.get("project_dir") or "")
    if not current_dir:
        current_dir = str(data.get("cwd") or "")
    dir_name = os.path.basename(current_dir.rstrip("/\\")) or current_dir or "~"
    dir_seg = "{}{}{}".format(WHITE, dir_name, RESET)

    line2_req = [dir_seg]
    line2_opt: List[Tuple[int, str]] = []

    git_seg = get_git_status(current_dir, data.get("vcs"))
    if git_seg:
        line2_opt.append((1, git_seg))

    pet_seg = render_pet_segment(agent_state, ctx_pct, wide)
    if pet_seg:
        line2_opt.append((1, pet_seg))

    mode_seg = render_cycle_mode(data.get("cycle_mode"))
    if mode_seg:
        line2_opt.append((2, mode_seg))

    sbx = data.get("sandbox")
    if isinstance(sbx, dict) and "enabled" in sbx:
        sbx_on = bool(sbx.get("enabled"))
        sbx_col = GREEN if sbx_on else DIM
        line2_opt.append(
            (4, "{}SBX:{}{}".format(sbx_col, "ON" if sbx_on else "OFF", RESET))
        )

    counts: List[str] = []
    task_count = int(data.get("task_count") or 0)
    artifact_count = int(data.get("artifact_count") or 0)
    if task_count > 0:
        counts.append("T:{}".format(task_count))
    if artifact_count > 0:
        counts.append("A:{}".format(artifact_count))
    if counts:
        line2_opt.append((3, "{}{}{}".format(DIM, " ".join(counts), RESET)))

    if wide:
        meta_parts: List[str] = []
        plan_tier = str(data.get("plan_tier") or "").strip()
        version = str(data.get("version") or "").strip()
        if plan_tier:
            meta_parts.append(plan_tier)
        if version:
            meta_parts.append("v" + version.lstrip("v"))
        if meta_parts:
            line2_opt.append((5, "{}{}{}".format(DIM, " ".join(meta_parts), RESET)))

    line2 = join_fitting(line2_req, line2_opt, max(38, term_width - 2))
    return "{}\n{}".format(line1, line2)


def main() -> int:
    try:
        cli_rc = handle_pet_cli(sys.argv)
        if cli_rc is not None:
            return cli_rc
        raw = sys.stdin.read()
        if not raw or not raw.strip():
            print("✦ Antigravity")
            return 0
        data = json.loads(raw)
        if not isinstance(data, dict):
            print("✦ Antigravity")
            return 0
        debug_path = os.environ.get("AGY_STATUSLINE_DEBUG", "").strip()
        if debug_path:
            try:
                with open(os.path.expanduser(debug_path), "w", encoding="utf-8") as df:
                    json.dump(
                        {
                            "stdin": data,
                            "candidates": resolve_transcript_candidates(data),
                        },
                        df,
                        indent=2,
                        ensure_ascii=False,
                    )
            except OSError:
                pass
        print(build_statusline(data))
        return 0
    except Exception:
        print("✦ Antigravity")
        return 0


if __name__ == "__main__":
    sys.exit(main())
