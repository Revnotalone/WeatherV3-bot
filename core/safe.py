# -*- coding: utf-8 -*-
"""Helper keamanan output: escape HTML/Markdown, potong teks, sanitasi angka."""
from __future__ import annotations

import html
import re
from typing import Any

_TAG_RE = re.compile(r"<[^>]+>")


def esc(value: Any) -> str:
    """Escape untuk parse_mode HTML. None -> string kosong."""
    if value is None:
        return ""
    return html.escape(str(value), quote=False)


def esc_attr(value: Any) -> str:
    if value is None:
        return ""
    return html.escape(str(value), quote=True)


def strip_tags(text: str) -> str:
    return _TAG_RE.sub("", text or "")


def md_escape(text: Any) -> str:
    """Escape karakter MarkdownV2 (kalau user memilih mode md)."""
    if text is None:
        return ""
    special = r"_*[]()~`>#+-=|{}.!\\"
    out = []
    for ch in str(text):
        if ch in special:
            out.append("\\")
        out.append(ch)
    return "".join(out)


_TAG_SPLIT_RE = re.compile(r"(<[^>]*>)")


def _safe_cut(text: str, limit: int) -> str:
    """Potong teks tanpa merusak tag HTML.

    Memotong buta di indeks ke-N bisa membelah `<b>...</b>` sehingga Telegram
    menolak pesan dengan "Can't parse entities" — dan pesan tidak terkirim
    sama sekali. Di sini kita potong di batas aman: buang tag yang terbelah,
    lalu tutup tag yang masih terbuka.
    """
    head = text[:limit]
    # Buang ekor yang merupakan tag belum lengkap, mis. "...<b" atau "...<b class="
    last_lt = head.rfind("<")
    if last_lt != -1 and ">" not in head[last_lt:]:
        head = head[:last_lt]

    # Tutup tag yang masih terbuka (stack sederhana; tag Telegram tidak nested
    # sembarangan, tapi stack tetap benar untuk <b><i>..</i></b>).
    stack: list[str] = []
    for part in _TAG_SPLIT_RE.split(head):
        if not part.startswith("<") or not part.endswith(">"):
            continue
        if part.startswith("</"):
            name = part[2:-1].strip().lower()
            for i in range(len(stack) - 1, -1, -1):
                if stack[i] == name:
                    del stack[i:]
                    break
        else:
            name = part[1:-1].split()[0].rstrip("/").lower()
            if name and not part.endswith("/>"):
                stack.append(name)
    closing = "".join(f"</{name}>" for name in reversed(stack))
    return head.rstrip() + closing


def clamp_text(text: str, limit: int = 4000) -> str:
    """Telegram membatasi 4096 karakter per pesan (HTML-aware, tidak pernah
    melebihi `limit`)."""
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    suffix = "\n…<i>(dipotong)</i>"
    if limit <= len(suffix) + 1:
        # Batas terlalu kecil untuk tag: buang tag, potong teks polos.
        return strip_tags(text)[:limit]
    budget = limit - len(suffix)
    cut = _safe_cut(text, budget)
    # Tag penutup menambah panjang; kecilkan anggaran sampai benar-benar muat.
    while len(cut) + len(suffix) > limit and budget > 0:
        budget -= max(1, len(cut) + len(suffix) - limit)
        cut = _safe_cut(text, max(0, budget))
    return cut + suffix


def safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value is None or value == "":
            return default
        f = float(value)
        if f != f or f in (float("inf"), float("-inf")):
            return default
        return f
    except (TypeError, ValueError):
        return default


def safe_int(value: Any, default: int | None = None) -> int | None:
    try:
        if value is None or value == "":
            return default
        return int(float(value))
    except (TypeError, ValueError):
        return default


def truncate_words(text: str, max_len: int = 60) -> str:
    if not text:
        return ""
    if len(text) <= max_len:
        return text
    cut = text[:max_len].rsplit(" ", 1)[0]
    return cut + "…"


def human_bytes(n: int | float) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.1f} {unit}" if unit != "B" else f"{int(n)} B"
        n /= 1024
    return f"{n:.1f} GB"


def human_duration(seconds: float) -> str:
    seconds = int(seconds)
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}h")
    if hours:
        parts.append(f"{hours}j")
    if minutes and not days:
        parts.append(f"{minutes}m")
    if not parts:
        parts.append(f"{secs}s")
    return " ".join(parts)
