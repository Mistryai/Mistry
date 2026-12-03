"""Modern Textual Terminal UI for Mistry 1.0 with VS Code themes & live animations."""

from __future__ import annotations

import asyncio
import os
import pathlib
import time
from typing import Optional

from rich.align import Align
from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Footer, Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

from .engine import DEFAULT_MODEL, EngineEvent, run_mistry
from .themes import THEME_PACK, load_saved_theme, save_theme

DELIVERABLE_EXTS = {
    ".pdf",
    ".xlsx",
    ".csv",
    ".dxf",
    ".ifc",
    ".docx",
    ".zip",
    ".json",
    ".md",
}

SPINNER_FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

IDLE_MESSAGES = [
    "Mistry runs the model, then checks the work the way a reviewing engineer would.",
    "Tracing requirements, verifying hard bounds, and delivering verified files.",
    "Press Ctrl+T or type /theme anytime to switch VS Code themes.",
    "Supports Claude Subscription (OAuth), local Claude login, or API key.",
]

SOLVER_VERBS = [
    "Inventorying workspace specs & governing revisions",
    "Extracting requirement traceability ledger",
    "Computing canonical engineering state in Python",
    "Generating deliverables from canonical state",
    "Running read-back bound verification on disk",
]

JUDGE_VERBS = [
    "Reviewing deliverables file-by-file, row-by-row",
    "Testing hard constraints in real time",
    "Auditing transition stages & component ratings",
    "Cross-checking lead times & numeric consistency",
]

LOGO_LINES = [
    " ███╗   ███╗██╗███████╗████████╗██████╗ ██╗   ██╗ ",
    " ████╗ ████║██║██╔════╝╚══██╔══╝██╔══██╗╚██╗ ██╔╝ ",
    " ██╔████╔██║██║███████╗   ██║   ██████╔╝ ╚████╔╝  ",
    " ██║╚██╔╝██║██║╚════██║   ██║   ██╔══██╗  ╚██╔╝   ",
    " ██║ ╚═╝ ██║██║███████║   ██║   ██║  ██║   ██║    ",
    " ╚═╝     ╚═╝╚═╝╚══════╝   ╚═╝   ╚═╝  ╚═╝   ╚═╝    ",
]

LOGO_WAVE = ["#3b82f6", "#60a5fa", "#38bdf8", "#818cf8", "#38bdf8", "#60a5fa"]


class ThemeModal(ModalScreen[Optional[str]]):
    """VS Code Theme Pack picker modal with live preview."""

    CSS = """
    ThemeModal {
        align: center middle;
        background: rgba(0, 0, 0, 0.55);
    }
    #theme_box {
        width: 54;
        height: auto;
        background: $surface;
        border: round $primary;
        padding: 1 2;
    }
    #theme_title {
        text-style: bold;
        color: $primary;
        padding-bottom: 1;
    }
    #theme_hint {
        color: $text-muted;
        padding-top: 1;
    }
    OptionList {
        height: 8;
        background: $panel;
        border: round $boost;
    }
    """

    def __init__(self, current_theme: str) -> None:
        super().__init__()
        self.current_theme = current_theme

    def compose(self) -> ComposeResult:
        with Vertical(id="theme_box"):
            yield Static("Choose Mistry Theme (VS Code Pack)", id="theme_title")
            options = [
                Option(
                    f"{'● ' if tid == self.current_theme else '  '}{label}",
                    id=tid,
                )
                for tid, label, _ in THEME_PACK
            ]
            yield OptionList(*options, id="theme_list")
            yield Static(
                "↑/↓ preview live  ·  Enter save  ·  Esc cancel",
                id="theme_hint",
            )

    def on_mount(self) -> None:
        ol = self.query_one("#theme_list", OptionList)
        for idx, (tid, _, _) in enumerate(THEME_PACK):
            if tid == self.current_theme:
                ol.highlighted = idx
                break
        ol.focus()

    def on_option_list_option_highlighted(
        self, event: OptionList.OptionHighlighted
    ) -> None:
        if event.option_id:
            self.app.theme = event.option_id

    def on_option_list_option_selected(
        self, event: OptionList.OptionSelected
    ) -> None:
        self.dismiss(event.option_id)

    def key_escape(self) -> None:
        self.app.theme = self.current_theme
        self.dismiss(None)


class MistryHeader(Static):
    """Modern top bar."""

    def set_state(self, model: str, status: str, cost: float, theme_id: str) -> None:
        t = Text()
        t.append(" MISTRY 1.0 ", style="bold white on #2563eb")
        t.append("  Engineering Agent Harness", style="bold")
        t.append("   ·   ", style="dim")
        t.append(f"{model}", style="bold")
        t.append("   ·   ", style="dim")
        if "PASS" in status:
            t.append(f"● {status}", style="bold green")
        elif "FAIL" in status:
            t.append(f"▲ {status}", style="bold red")
        elif "RUNNING" in status or "AUDIT" in status:
            t.append(f"◌ {status}", style="bold cyan")
        else:
            t.append(f"● {status}", style="bold blue")
        t.append(f"   ·   ${cost:.2f}", style="dim")
        t.append(f"   ·   [{theme_id}]", style="dim")
        self.update(t)


class SidebarPanel(Static):
    """Left live-updating pipeline & hard-constraint status panel."""

    def render_status(
        self,
        *,
        active_stage: str,
        pipeline_step: int,
        running: bool,
        frame: int,
        cycle: int,
        verdict: str,
        workdir: pathlib.Path,
        auth_mode: str,
    ) -> None:
        t = Text()
        t.append("PIPELINE\n", style="bold dim")
        steps = [
            "Discover & Scope",
            "Plan & Analyze",
            "Build & Execute",
            "Verify & Test",
            "Independent Audit",
        ]
        spin = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
        for idx, label in enumerate(steps):
            if verdict == "PASS" or (running and idx < pipeline_step) or (
                not running and verdict != "PENDING" and idx < 4
            ):
                t.append(f" ✓ {label}\n", style="bold green")
            elif running and idx == pipeline_step:
                suffix = f" #{cycle}" if idx == 4 and cycle > 0 else ""
                t.append(f" {spin} {label}{suffix}\n", style="bold cyan")
            else:
                t.append(f" ○ {label}\n", style="dim")

        t.append("\nHARD CONSTRAINTS\n", style="bold dim")
        if verdict == "PASS":
            t.append(" ● VERDICT: PASS\n", style="bold green")
        elif verdict == "FAIL":
            t.append(f" ▲ CYCLE #{cycle}: FAIL\n", style="bold red")
        elif cycle > 0:
            t.append(f" {spin} AUDITING #{cycle}\n", style="bold cyan")
        else:
            t.append(" ○ Pending audit\n", style="dim")

        t.append("\nWORKSPACE\n", style="bold dim")
        t.append(f" {workdir.name or str(workdir)}\n", style="bold")
        t.append(f" {auth_mode}\n", style="dim")
        self.update(t)


class LiveTicker(Static):
    """Animated live status ticker (like Claude Code's rotating status line)."""

    def render_tick(
        self,
        *,
        frame: int,
        running: bool,
        active_stage: str,
        elapsed_sec: int,
        last_tool: str,
    ) -> None:
        t = Text()
        if not running:
            idx = (frame // 25) % len(IDLE_MESSAGES)
            pulse = "◈" if (frame // 5) % 2 == 0 else "◇"
            t.append(f" {pulse} ", style="bold blue")
            t.append(IDLE_MESSAGES[idx], style="italic")
        else:
            spin = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
            verbs = JUDGE_VERBS if "judge" in active_stage else SOLVER_VERBS
            verb = verbs[(frame // 18) % len(verbs)]
            mins, secs = divmod(elapsed_sec, 60)
            t.append(f" {spin} ", style="bold cyan")
            t.append(f"{verb}… ", style="bold")
            t.append(f"({mins:02d}:{secs:02d})", style="dim")
            if last_tool:
                t.append(f"  ·  {last_tool[:60]}", style="dim")
        self.update(t)


class WelcomeLogo(Static):
    """Centered animated Mistry logo (similar to Claude Code's welcome animation)."""

    def render_frame(self, frame: int, workdir: pathlib.Path, auth_mode: str, model: str) -> None:
        t = Text()
        t.append("\n")
        for row_idx, line in enumerate(LOGO_LINES):
            color = LOGO_WAVE[(row_idx + (frame // 3)) % len(LOGO_WAVE)]
            t.append(line + "\n", style=f"bold {color}")
        spin = SPINNER_FRAMES[frame % len(SPINNER_FRAMES)]
        t.append(f"\n {spin}  Mistry 1.0 · The agent harness for engineering\n", style="bold")
        t.append(f"    Workspace: {workdir}\n", style="dim")
        t.append(f"    Auth: {auth_mode}  ·  Model: {model}\n", style="dim")
        t.append("    Type a task below or press Ctrl+T to switch themes\n", style="italic dim")
        self.update(Align.center(t, vertical="middle"))


class DeliverablesBar(Static):
    """Bottom deliverables strip modeled after the Mistry contract bar."""

    def refresh_files(self, workdir: pathlib.Path, passed: Optional[bool]) -> None:
        t = Text()
        t.append(" deliverables: ", style="italic dim")
        found = []
        if workdir.exists():
            for p in sorted(workdir.iterdir()):
                if (
                    p.is_file()
                    and p.suffix.lower() in DELIVERABLE_EXTS
                    and not p.name.startswith(".")
                ):
                    found.append(p.name)
            out_dir = workdir / "output"
            if out_dir.is_dir():
                for p in sorted(out_dir.iterdir()):
                    if p.is_file() and p.suffix.lower() in DELIVERABLE_EXTS:
                        found.append(f"output/{p.name}")

        if not found:
            t.append("(none yet)", style="dim")
        else:
            mark = " ✓" if passed is True else " !" if passed is False else ""
            mark_style = (
                "bold green"
                if passed is True
                else "bold red"
                if passed is False
                else "dim"
            )
            for idx, name in enumerate(found[:5]):
                if idx:
                    t.append("  ")
                t.append(f" {name}", style="bold reverse")
                if mark:
                    t.append(mark, style=f"{mark_style} reverse")
                t.append(" ", style="reverse")
            if len(found) > 5:
                t.append(f"  +{len(found) - 5} more", style="dim")
        self.update(t)


class MistryApp(App):
    """Mistry 1.0 Interactive Engineering Harness TUI."""

    CSS = """
    Screen {
        background: $background;
        color: $foreground;
    }
    MistryHeader {
        dock: top;
        height: 2;
        background: $surface;
        border-bottom: solid $panel;
        padding: 0 1;
    }
    #main_row {
        height: 1fr;
    }
    SidebarPanel {
        width: 26;
        background: $surface;
        border-right: solid $panel;
        padding: 1 1;
    }
    #center_col {
        width: 1fr;
        padding: 0 1;
    }
    LiveTicker {
        height: 2;
        padding: 0 1;
        border-bottom: dashed $panel;
    }
    WelcomeLogo {
        height: 1fr;
        background: $surface;
        border: round $panel;
        margin: 1 0;
    }
    RichLog {
        height: 1fr;
        background: $surface;
        border: round $panel;
        margin: 1 0;
        padding: 0 1;
        scrollbar-size: 1 1;
        display: none;
    }
    DeliverablesBar {
        height: 2;
        padding: 0 1;
        background: $panel;
        border-top: solid $boost;
    }
    Input {
        dock: bottom;
        margin: 0 1 1 1;
        background: $surface;
        color: $foreground;
        border: round $primary;
    }
    Footer {
        background: $panel;
    }
    """

    BINDINGS = [
        Binding("ctrl+t", "choose_theme", "Theme"),
        Binding("ctrl+x", "cancel_run", "Stop Run"),
        Binding("ctrl+c", "quit", "Quit"),
    ]

    def __init__(
        self,
        *,
        workdir: pathlib.Path,
        model: str = DEFAULT_MODEL,
        initial_task: Optional[str] = None,
        timeout_sec: Optional[int] = None,
        enable_judge: bool = True,
        ask_theme_on_start: bool = True,
    ) -> None:
        super().__init__()
        self.workdir = workdir.resolve()
        self.model = model
        self.initial_task = initial_task
        self.timeout_sec = timeout_sec
        self.enable_judge = enable_judge
        self.ask_theme_on_start = ask_theme_on_start
        self._cancel_event: Optional[asyncio.Event] = None
        self._task_running = False
        self._run_started_at = 0.0
        self._last_tool = ""
        self._total_cost = 0.0
        self._cycle = 0
        self._verdict = "PENDING"
        self._active_stage = "idle"
        self._pipeline_step = 0
        self._passed: Optional[bool] = None
        self._frame = 0
        self._has_started_log = False

    def _auth_mode(self) -> str:
        if os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get(
            "ANTHROPIC_API_KEY", ""
        ).startswith("sk-ant-oat"):
            return "Claude Subscription"
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "Anthropic API Key"
        return "Local Claude Login"

    def compose(self) -> ComposeResult:
        yield MistryHeader(id="header")
        with Horizontal(id="main_row"):
            yield SidebarPanel(id="sidebar")
            with Vertical(id="center_col"):
                yield LiveTicker(id="ticker")
                yield WelcomeLogo(id="welcome")
                yield RichLog(id="log", wrap=True, highlight=True, markup=False)
                yield DeliverablesBar(id="deliverables")
        yield Input(
            placeholder="Enter engineering task (or /theme to switch themes)...",
            id="task_input",
        )
        yield Footer()

    def on_mount(self) -> None:
        for _, _, theme_obj in THEME_PACK:
            self.register_theme(theme_obj)

        saved = load_saved_theme()
        self.theme = saved or "dracula"
        self._sync_ui("READY")
        self.set_interval(0.14, self._on_tick)

        if saved is None and self.ask_theme_on_start and not self.initial_task:
            self.action_choose_theme()

        if self.initial_task:
            self._start_task(self.initial_task)

    def _on_tick(self) -> None:
        self._frame += 1
        elapsed = int(time.monotonic() - self._run_started_at) if self._task_running else 0
        self.query_one("#ticker", LiveTicker).render_tick(
            frame=self._frame,
            running=self._task_running,
            active_stage=self._active_stage,
            elapsed_sec=elapsed,
            last_tool=self._last_tool,
        )
        if self._task_running:
            self.query_one("#sidebar", SidebarPanel).render_status(
                active_stage=self._active_stage,
                pipeline_step=self._pipeline_step,
                running=self._task_running,
                frame=self._frame,
                cycle=self._cycle,
                verdict=self._verdict,
                workdir=self.workdir,
                auth_mode=self._auth_mode(),
            )
        if not self._has_started_log:
            self.query_one("#welcome", WelcomeLogo).render_frame(
                self._frame, self.workdir, self._auth_mode(), self.model
            )

    def _sync_ui(self, status: str) -> None:
        self.query_one("#header", MistryHeader).set_state(
            self.model, status, self._total_cost, self.theme
        )
        self.query_one("#sidebar", SidebarPanel).render_status(
            active_stage=self._active_stage,
            pipeline_step=self._pipeline_step,
            running=self._task_running,
            frame=self._frame,
            cycle=self._cycle,
            verdict=self._verdict,
            workdir=self.workdir,
            auth_mode=self._auth_mode(),
        )
        self.query_one("#deliverables", DeliverablesBar).refresh_files(
            self.workdir, self._passed
        )

    def action_choose_theme(self) -> None:
        def _after_pick(chosen: Optional[str]) -> None:
            if chosen:
                self.theme = chosen
                save_theme(chosen)
            self._sync_ui("RUNNING" if self._task_running else "READY")

        self.push_screen(ThemeModal(self.theme), _after_pick)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        task = event.value.strip()
        if not task:
            return
        event.input.value = ""
        if task.lower() in ("/theme", "theme"):
            self.action_choose_theme()
            return
        if self._task_running:
            return
        self._start_task(task)

    def action_cancel_run(self) -> None:
        if self._cancel_event and not self._cancel_event.is_set():
            self._cancel_event.set()
            self.query_one("#log", RichLog).write("[mistry] Cancellation requested...")

    def _show_log_pane(self) -> None:
        if not self._has_started_log:
            self._has_started_log = True
            self.query_one("#welcome", WelcomeLogo).display = False
            self.query_one("#log", RichLog).display = True

    @work(exclusive=True)
    async def _start_task(self, task: str) -> None:
        self._show_log_pane()
        self._task_running = True
        self._run_started_at = time.monotonic()
        self._last_tool = ""
        self._cancel_event = asyncio.Event()
        self._cycle = 0
        self._pipeline_step = 0
        self._verdict = "PENDING"
        self._passed = None
        log = self.query_one("#log", RichLog)
        log.write(f"\n>>> TASK: {task}\n")
        self._sync_ui("RUNNING")

        async def handle_event(ev: EngineEvent) -> None:
            if ev.cost_usd is not None and ev.kind == "cost":
                self._total_cost += ev.cost_usd
            if ev.kind == "stage":
                self._active_stage = ev.role
                self._cycle = ev.cycle
                if "judge" in ev.role:
                    self._pipeline_step = 4
                elif "solver-fix" in ev.role:
                    self._pipeline_step = 3
                else:
                    self._pipeline_step = 0
                log.write(f"\n=== [{ev.role}] {ev.message} ===")
                self._sync_ui(f"RUNNING ({ev.role})")
            elif ev.kind == "tool":
                self._last_tool = ev.message
                low = ev.message.lower()
                if "judge" in ev.role:
                    self._pipeline_step = 4
                elif any(k in low for k in ("verify", "pytest", "test", "check", "audit")):
                    self._pipeline_step = max(self._pipeline_step, 3)
                elif any(k in low for k in ("write", "edit", "zip", "build")):
                    self._pipeline_step = max(self._pipeline_step, 2)
                elif any(k in low for k in ("python", "calc", "plan", "model")):
                    self._pipeline_step = max(self._pipeline_step, 1)
                log.write(f"  [{ev.role}] {ev.message}")
                self.query_one("#deliverables", DeliverablesBar).refresh_files(
                    self.workdir, self._passed
                )
            elif ev.kind == "text":
                log.write(f"  [{ev.role}] {ev.message}")
            elif ev.kind == "verdict":
                self._verdict = "PASS" if ev.passed else "FAIL"
                self._passed = ev.passed
                log.write(f"\n--- [{ev.role}] VERDICT: {self._verdict} ---")
                log.write(ev.message)
                self._sync_ui(f"AUDIT: {self._verdict}")
            elif ev.kind == "error":
                log.write(f"  [ERROR:{ev.role}] {ev.message}")
            elif ev.kind == "done":
                self._passed = ev.passed
                status = "VERIFIED PASS" if ev.passed else "FINISHED"
                log.write(
                    f"\n=== MISTRY {status} (Total cost: ${self._total_cost:.4f}) ==="
                )
                if ev.message:
                    log.write(ev.message)
                self._sync_ui(status)

        try:
            await run_mistry(
                task=task,
                workdir=self.workdir,
                on_event=handle_event,
                model=self.model,
                timeout_sec=self.timeout_sec,
                enable_judge=self.enable_judge,
                cancel_event=self._cancel_event,
            )
        finally:
            self._task_running = False
            self._last_tool = ""
