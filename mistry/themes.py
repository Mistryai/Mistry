"""VS Code theme pack & user preference persistence for Mistry 1.0."""

from __future__ import annotations

import json
import pathlib
from typing import Optional

from textual.theme import Theme

CONFIG_PATH = pathlib.Path.home() / ".config" / "mistry" / "config.json"

THEME_PACK: list[tuple[str, str, Theme]] = [
    (
        "vscode-dark",
        "VS Code Dark+ (Default Dark)",
        Theme(
            name="vscode-dark",
            primary="#3b82f6",
            secondary="#60a5fa",
            accent="#38bdf8",
            foreground="#d4d4d4",
            background="#1e1e1e",
            surface="#252526",
            panel="#2d2d30",
            success="#4ec9b0",
            warning="#dcdcaa",
            error="#f44747",
            dark=True,
        ),
    ),
    (
        "vscode-light",
        "VS Code Light+ (Blueprint Light)",
        Theme(
            name="vscode-light",
            primary="#1d4ed8",
            secondary="#2563eb",
            accent="#0284c7",
            foreground="#1e293b",
            background="#f8fafc",
            surface="#ffffff",
            panel="#f1f5f9",
            success="#16a34a",
            warning="#d97706",
            error="#dc2626",
            dark=False,
        ),
    ),
    (
        "tokyo-night",
        "Tokyo Night (VS Code)",
        Theme(
            name="tokyo-night",
            primary="#7aa2f7",
            secondary="#bb9af7",
            accent="#7dcfff",
            foreground="#c0caf5",
            background="#1a1b26",
            surface="#1f2335",
            panel="#24283b",
            success="#9ece6a",
            warning="#e0af68",
            error="#f7768e",
            dark=True,
        ),
    ),
    (
        "dracula",
        "Dracula (VS Code)",
        Theme(
            name="dracula",
            primary="#bd93f9",
            secondary="#ff79c6",
            accent="#8be9fd",
            foreground="#f8f8f2",
            background="#282a36",
            surface="#21222c",
            panel="#343746",
            success="#50fa7b",
            warning="#f1fa8c",
            error="#ff5555",
            dark=True,
        ),
    ),
    (
        "nord",
        "Nord (VS Code)",
        Theme(
            name="nord",
            primary="#88c0d0",
            secondary="#81a1c1",
            accent="#5e81ac",
            foreground="#eceff4",
            background="#2e3440",
            surface="#3b4252",
            panel="#434c5e",
            success="#a3be8c",
            warning="#ebcb8b",
            error="#bf616a",
            dark=True,
        ),
    ),
    (
        "solarized-light",
        "Solarized Light (VS Code)",
        Theme(
            name="solarized-light",
            primary="#268bd2",
            secondary="#2aa198",
            accent="#6c71c4",
            foreground="#586e75",
            background="#fdf6e3",
            surface="#eee8d5",
            panel="#e6dfc8",
            success="#859900",
            warning="#b58900",
            error="#dc322f",
            dark=False,
        ),
    ),
]


def load_saved_theme() -> Optional[str]:
    if not CONFIG_PATH.exists():
        return None
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        t = data.get("theme")
        valid = {tid for tid, _, _ in THEME_PACK}
        return t if t in valid else None
    except Exception:
        return None


def save_theme(theme_name: str) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = {}
    if CONFIG_PATH.exists():
        try:
            data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data["theme"] = theme_name
    CONFIG_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
