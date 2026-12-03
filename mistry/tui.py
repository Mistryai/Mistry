"""Textual Terminal UI for Mistry 1.0 — Engineering agent harness."""

from __future__ import annotations

import asyncio
import pathlib
from typing import Optional

from rich.text import Text
from textual import work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Input, RichLog, Static

from .engine import DEFAULT_MODEL, EngineEvent, run_mistry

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


class MistryHeader(Static):
    """Top bar matching Mistry 1.0 brand."""

    def set_state(self, model: str, status: str, cost: float) -> None:
        t = Text()
        t.append(" Mistry 1.0 ", style="bold white on #1d4ed8")
        t.append("  Engineering agent harness", style="bold #0f172a")
        t.append("  |  ", style="#94a3b8")
        t.append(f"model: {model}", style="#334155")
        t.append("  |  ", style="#94a3b8")
        badge_style = (
            "bold #16a34a"
            if "PASS" in status
            else "bold #dc2626"
            if "FAIL" in status
            else "bold #1d4ed8"
        )
        t.append(status, style=badge_style)
        t.append(f"  (${cost:.2f})", style="#64748b")
        self.update(t)


class SidebarPanel(Static):
    """Left engineering pipeline & hard-constraint status panel."""

    def render_status(
        self,
        *,
        active_stage: str,
        cycle: int,
        verdict: str,
        workdir: pathlib.Path,
        auth_mode: str,
    ) -> None:
        t = Text()
        t.append("PIPELINE\n", style="bold #64748b")
        stages = [
            ("1. Corpus & Specs", "solver"),
            ("2. Requirement Ledger", "solver"),
            ("3. Canonical Build", "solver"),
            ("4. Read-Back Verify", "solver"),
            ("5. Reviewing Engineer", "judge"),
        ]
        for label, key in stages:
            is_active = (key == "judge" and "judge" in active_stage) or (
                key == "solver" and "solver" in active_stage
            )
            prefix = "▸ " if is_active else "  "
            style = "bold #1d4ed8" if is_active else "#334155"
            t.append(f"{prefix}{label}\n", style=style)

        t.append("\nHARD CONSTRAINTS\n", style="bold #64748b")
        if verdict == "PASS":
            t.append(" ● VERDICT: PASS\n", style="bold #16a34a")
        elif verdict == "FAIL":
            t.append(f" ▲ CYCLE #{cycle}: FAIL\n", style="bold #dc2626")
        elif cycle > 0:
            t.append(f" ◌ AUDITING CYCLE #{cycle}\n", style="bold #1d4ed8")
        else:
            t.append(" ○ Pending audit\n", style="#64748b")

        t.append("\nWORKSPACE\n", style="bold #64748b")
        t.append(f" {workdir.name or str(workdir)}\n", style="#0f172a")
        t.append(f" Auth: {auth_mode}\n", style="#475569")
        self.update(t)


class DeliverablesBar(Static):
    """Bottom deliverables strip modeled after the Mistry contract bar."""

    def refresh_files(self, workdir: pathlib.Path, passed: Optional[bool]) -> None:
        t = Text()
        t.append("deliverables, checked against contract:  ", style="italic #64748b")
        found = []
        for p in sorted(workdir.iterdir()):
            if p.is_file() and p.suffix.lower() in DELIVERABLE_EXTS and not p.name.startswith("."):
                found.append(p.name)
        out_dir = workdir / "output"
        if out_dir.is_dir():
            for p in sorted(out_dir.iterdir()):
                if p.is_file() and p.suffix.lower() in DELIVERABLE_EXTS:
                    found.append(f"output/{p.name}")

        if not found:
            t.append("(no deliverable files yet)", style="#94a3b8")
        else:
            mark = " ✓" if passed is True else " !" if passed is False else ""
            mark_style = (
                "bold #16a34a"
                if passed is True
                else "bold #dc2626"
                if passed is False
                else "#64748b"
            )
            for idx, name in enumerate(found[:6]):
                if idx:
                    t.append("  ", style="#94a3b8")
                t.append(f"[ {name}", style="bold #0f172a on #e2e8f0")
                if mark:
                    t.append(mark, style=f"{mark_style} on #e2e8f0")
                t.append(" ]", style="bold #0f172a on #e2e8f0")
        self.update(t)


class MistryApp(App):
    """Mistry 1.0 Interactive Engineering Harness TUI."""

    CSS = """
    Screen {
        background: #f8fafc;
        color: #0f172a;
    }
    MistryHeader {
        dock: top;
        height: 2;
        background: #ffffff;
        border-bottom: solid #cbd5e1;
        padding: 0 1;
    }
    #main_row {
        height: 1fr;
    }
    SidebarPanel {
        width: 28;
        background: #ffffff;
        border-right: solid #cbd5e1;
        padding: 1 1;
    }
    #center_col {
        width: 1fr;
        padding: 0 1;
    }
    #banner {
        height: 3;
        padding: 0 1;
        color: #334155;
        border-bottom: dashed #cbd5e1;
    }
    RichLog {
        height: 1fr;
        background: #ffffff;
        border: solid #cbd5e1;
        margin: 1 0;
        padding: 0 1;
    }
    DeliverablesBar {
        height: 2;
        padding: 0 1;
        background: #f1f5f9;
        border-top: solid #cbd5e1;
    }
    Input {
        dock: bottom;
        margin: 0 1 1 1;
        background: #ffffff;
        color: #0f172a;
        border: solid #1d4ed8;
    }
    Footer {
        background: #e2e8f0;
        color: #334155;
    }
    """

    BINDINGS = [
        Binding("ctrl+c", "quit", "Quit"),
        Binding("ctrl+x", "cancel_run", "Stop Run"),
    ]

    def __init__(
        self,
        *,
        workdir: pathlib.Path,
        model: str = DEFAULT_MODEL,
        initial_task: Optional[str] = None,
        timeout_sec: Optional[int] = None,
        enable_judge: bool = True,
    ) -> None:
        super().__init__()
        self.workdir = workdir.resolve()
        self.model = model
        self.initial_task = initial_task
        self.timeout_sec = timeout_sec
        self.enable_judge = enable_judge
        self._cancel_event: Optional[asyncio.Event] = None
        self._running = False
        self._total_cost = 0.0
        self._cycle = 0
        self._verdict = "PENDING"
        self._active_stage = "idle"
        self._passed: Optional[bool] = None

    def _auth_mode(self) -> str:
        import os

        if os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY", "").startswith("sk-ant-oat"):
            return "Claude Subscription"
        if os.environ.get("ANTHROPIC_API_KEY"):
            return "Anthropic API Key"
        return "Local Claude Login"

    def compose(self) -> ComposeResult:
        yield MistryHeader(id="header")
        with Horizontal(id="main_row"):
            yield SidebarPanel(id="sidebar")
            with Vertical(id="center_col"):
                yield Static(
                    "Mistry runs the model, then checks the work the way a reviewing engineer would.",
                    id="banner",
                )
                yield RichLog(id="log", wrap=True, highlight=True, markup=False)
                yield DeliverablesBar(id="deliverables")
        yield Input(
            placeholder="Enter engineering task (e.g., Inspect specs in this folder and generate deliverables)...",
            id="task_input",
        )
        yield Footer()

    def on_mount(self) -> None:
        self._sync_ui("READY")
        log = self.query_one("#log", RichLog)
        log.write(f"Workspace: {self.workdir}")
        log.write(f"Auth: {self._auth_mode()}  |  Model: {self.model}")
        if self.initial_task:
            self._start_task(self.initial_task)

    def _sync_ui(self, status: str) -> None:
        self.query_one("#header", MistryHeader).set_state(
            self.model, status, self._total_cost
        )
        self.query_one("#sidebar", SidebarPanel).render_status(
            active_stage=self._active_stage,
            cycle=self._cycle,
            verdict=self._verdict,
            workdir=self.workdir,
            auth_mode=self._auth_mode(),
        )
        self.query_one("#deliverables", DeliverablesBar).refresh_files(
            self.workdir, self._passed
        )

    def on_input_submitted(self, event: Input.Submitted) -> None:
        task = event.value.strip()
        if not task or self._running:
            return
        event.input.value = ""
        self._start_task(task)

    def action_cancel_run(self) -> None:
        if self._cancel_event and not self._cancel_event.is_set():
            self._cancel_event.set()
            self.query_one("#log", RichLog).write("[mistry] Cancellation requested...")

    @work(exclusive=True)
    async def _start_task(self, task: str) -> None:
        self._running = True
        self._cancel_event = asyncio.Event()
        self._cycle = 0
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
                log.write(f"\n=== [{ev.role}] {ev.message} ===")
                self._sync_ui(f"RUNNING ({ev.role})")
            elif ev.kind == "tool":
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
                log.write(f"\n=== MISTRY {status} (Total cost: ${self._total_cost:.4f}) ===")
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
            self._running = False
