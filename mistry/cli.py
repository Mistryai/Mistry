"""CLI entrypoint for Mistry 1.0."""

from __future__ import annotations

import argparse
import asyncio
import os
import pathlib
import sys

from rich.console import Console

from . import __version__
from .engine import DEFAULT_MODEL, EngineEvent, find_cli_js, find_node_bin, run_mistry
from .tui import MistryApp

console = Console()


def _cmd_doctor() -> int:
    console.print(f"[bold blue]Mistry {__version__}[/bold blue] — Environment Check")
    ok = True
    try:
        node = find_node_bin()
        console.print(f"  [green]✓[/green] Node.js: {node}")
    except FileNotFoundError as exc:
        console.print(f"  [red]✗[/red] Node.js: {exc}")
        ok = False

    try:
        cli_js = find_cli_js()
        size_mb = cli_js.stat().st_size / (1024 * 1024)
        console.print(f"  [green]✓[/green] Engine bundle: {cli_js} ({size_mb:.2f} MiB)")
    except FileNotFoundError as exc:
        console.print(f"  [red]✗[/red] Engine bundle: {exc}")
        ok = False

    if os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY", "").startswith("sk-ant-oat"):
        console.print("  [green]✓[/green] Auth: ANTHROPIC_AUTH_TOKEN (Claude subscription)")
    elif os.environ.get("ANTHROPIC_API_KEY"):
        console.print("  [green]✓[/green] Auth: ANTHROPIC_API_KEY")
    elif (pathlib.Path.home() / ".claude" / ".credentials.json").exists():
        console.print("  [green]✓[/green] Auth: ~/.claude/.credentials.json (local Claude login)")
    else:
        console.print("  [yellow]![/yellow] Auth: No token found (set ANTHROPIC_AUTH_TOKEN, ANTHROPIC_API_KEY, or run `claude login`)")

    return 0 if ok else 1


async def _run_headless(
    *,
    task: str,
    workdir: pathlib.Path,
    model: str,
    timeout_sec: int | None,
    enable_judge: bool,
) -> int:
    async def on_event(ev: EngineEvent) -> None:
        if ev.kind == "stage":
            console.rule(f"[bold blue]{ev.role}[/bold blue] {ev.message}")
        elif ev.kind == "tool":
            console.print(f"  [dim][{ev.role}][/dim] {ev.message}")
        elif ev.kind == "verdict":
            color = "green" if ev.passed else "red"
            label = "PASS" if ev.passed else "FAIL"
            console.print(f"\n[bold {color}]VERDICT: {label}[/bold {color}]\n{ev.message}\n")
        elif ev.kind == "error":
            console.print(f"[red][{ev.role}][/red] {ev.message}")
        elif ev.kind == "done":
            status = "[bold green]PASS[/bold green]" if ev.passed else "[bold yellow]DONE[/bold yellow]"
            console.print(f"\nMistry {status} | total cost: ${ev.cost_usd or 0:.4f}")
            if ev.message:
                console.print(ev.message)

    passed, _, _ = await run_mistry(
        task=task,
        workdir=workdir,
        on_event=on_event,
        model=model,
        timeout_sec=timeout_sec,
        enable_judge=enable_judge,
    )
    return 0 if passed else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="mistry",
        description="Mistry 1.0 — The agent harness for engineering.",
    )
    parser.add_argument("--version", action="version", version=f"mistry {__version__}")
    parser.add_argument("-C", "--workdir", default=".", help="Workspace directory")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Model name")
    parser.add_argument("--timeout", type=int, default=None, help="Wall-clock timeout in seconds")
    parser.add_argument("--no-judge", action="store_true", help="Disable Hard-Gate Judge loop")

    sub = parser.add_subparsers(dest="command")
    p_run = sub.add_parser("run", help="Run an engineering task")
    p_run.add_argument("task", help="Engineering task instruction")
    p_run.add_argument("--tui", action="store_true", help="Launch in interactive TUI")

    sub.add_parser("doctor", help="Check runtime & authentication setup")

    args = parser.parse_args(argv)
    workdir = pathlib.Path(args.workdir).resolve()

    if args.command == "doctor":
        return _cmd_doctor()

    if args.command == "run":
        if args.tui:
            app = MistryApp(
                workdir=workdir,
                model=args.model,
                initial_task=args.task,
                timeout_sec=args.timeout,
                enable_judge=not args.no_judge,
            )
            app.run()
            return 0
        return asyncio.run(
            _run_headless(
                task=args.task,
                workdir=workdir,
                model=args.model,
                timeout_sec=args.timeout,
                enable_judge=not args.no_judge,
            )
        )

    # Default: launch interactive Mistry TUI
    app = MistryApp(
        workdir=workdir,
        model=args.model,
        timeout_sec=args.timeout,
        enable_judge=not args.no_judge,
    )
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
