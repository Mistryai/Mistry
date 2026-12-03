"""Core execution engine for Mistry 1.0 (Solver + Fresh Hard-Gate Judge loop)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import pathlib
import shutil
import tempfile
import time
import uuid
from typing import Awaitable, Callable

from .prompts import (
    JUDGE_SYSTEM_PROMPT,
    SOLVER_SYSTEM_PROMPT,
    build_judge_prompt,
    build_resume_fix_prompt,
    parse_judge_verdict,
)

DEFAULT_MODEL = "claude-opus-5-5"
MIN_JUDGE_BUDGET_SEC = 300


@dataclasses.dataclass
class EngineEvent:
    kind: str  # "stage" | "tool" | "text" | "verdict" | "cost" | "error" | "done"
    role: str
    message: str
    cycle: int = 0
    passed: bool | None = None
    cost_usd: float | None = None


EventCallback = Callable[[EngineEvent], Awaitable[None]]


def find_cli_js() -> pathlib.Path:
    bundled = pathlib.Path(__file__).resolve().parent / "bin" / "cli.js"
    if bundled.exists():
        return bundled
    raise FileNotFoundError(f"Bundled cli.js not found at {bundled}")


def find_node_bin() -> str:
    for candidate in (
        os.environ.get("MISTRY_NODE_BIN"),
        shutil.which("node"),
        str(pathlib.Path.home() / ".local" / "bin" / "node"),
    ):
        if candidate and pathlib.Path(candidate).exists():
            return candidate
    raise FileNotFoundError("Node.js (>= 20) is required on PATH to run Mistry.")


def _seed_claude_credentials(target_cfg_dir: pathlib.Path) -> None:
    """Copies user's existing Claude subscription credentials if present."""
    src_cfg = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR") or (pathlib.Path.home() / ".claude"))
    for fname in (".credentials.json", "credentials.json"):
        src = src_cfg / fname
        if src.exists():
            try:
                shutil.copy2(src, target_cfg_dir / fname)
            except OSError:
                pass


def _build_env(
    *,
    role_home: pathlib.Path,
    role_cfg: pathlib.Path,
    timeout_sec: int | None,
    enable_verify_optimize: bool,
) -> dict[str, str]:
    env = dict(os.environ)
    env["HOME"] = str(role_home)
    env["CLAUDE_CONFIG_DIR"] = str(role_cfg)
    env["CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"] = "1"
    env["CLAUDE_CODE_DISABLE_AUTO_UPDATE"] = "1"
    env["CLAUDE_CODE_UNATTENDED_RETRY"] = "1"
    env["PLE_DELIVERABLE_GATE"] = "1" if enable_verify_optimize else "0"
    env["PLE_ENG_PROMPT"] = "1" if enable_verify_optimize else "0"
    env["PLE_ENG_COMPACTION"] = "1"
    env["PLE_COMPACT_TOOL_RESULTS"] = "1"
    env["PLE_VERIFY_OPTIMIZE"] = "1" if enable_verify_optimize else "0"

    if timeout_sec:
        env["PLE_TIMEOUT_SEC"] = str(timeout_sec)
        env["AGENT_TIMEOUT_SEC"] = str(timeout_sec)

    # Subscription OAuth token takes precedence over ANTHROPIC_API_KEY
    token = env.get("ANTHROPIC_AUTH_TOKEN")
    if token:
        env.pop("ANTHROPIC_API_KEY", None)
    elif env.get("ANTHROPIC_API_KEY", "").startswith("sk-ant-oat"):
        env["ANTHROPIC_AUTH_TOKEN"] = env.pop("ANTHROPIC_API_KEY")

    return env


async def _run_claude_turn(
    *,
    node_bin: str,
    cli_js: pathlib.Path,
    role: str,
    cycle: int,
    workdir: pathlib.Path,
    role_home: pathlib.Path,
    role_cfg: pathlib.Path,
    sys_prompt: str,
    prompt_text: str,
    model: str,
    timeout_sec: int | None,
    enable_verify_optimize: bool,
    on_event: EventCallback,
    session_id: str | None = None,
    resume_id: str | None = None,
    cancel_event: asyncio.Event | None = None,
) -> tuple[int, str, float]:
    env = _build_env(
        role_home=role_home,
        role_cfg=role_cfg,
        timeout_sec=timeout_sec,
        enable_verify_optimize=enable_verify_optimize,
    )

    argv = [
        node_bin,
        str(cli_js),
        "-p",
        prompt_text,
        "--model",
        model,
        "--dangerously-skip-permissions",
        "--system-prompt",
        sys_prompt,
        "--verbose",
        "--output-format",
        "stream-json",
    ]
    if resume_id:
        argv.extend(["--resume", resume_id])
    elif session_id:
        argv.extend(["--session-id", session_id])

    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(workdir),
        env=env,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        limit=10 * 1024 * 1024,
    )

    final_message = ""
    turn_cost = 0.0

    async def _watch_cancel() -> None:
        if cancel_event is None:
            return
        await cancel_event.wait()
        if proc.returncode is None:
            proc.terminate()

    cancel_task = asyncio.create_task(_watch_cancel()) if cancel_event else None

    try:
        assert proc.stdout is not None
        while True:
            raw = await proc.stdout.readline()
            if not raw:
                break
            line = raw.decode("utf-8", "replace").strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue

            etype = ev.get("type")
            if etype == "assistant":
                msg = ev.get("message", {})
                for block in msg.get("content", []):
                    btype = block.get("type")
                    if btype == "tool_use":
                        name = block.get("name", "")
                        inp = block.get("input", {})
                        detail = (
                            inp.get("command")
                            or inp.get("file_path")
                            or inp.get("path")
                            or inp.get("pattern")
                            or ""
                        )
                        await on_event(
                            EngineEvent(
                                kind="tool",
                                role=role,
                                cycle=cycle,
                                message=f"{name}: {str(detail).splitlines()[0][:120]}",
                            )
                        )
                    elif btype == "text":
                        txt = str(block.get("text") or "").strip()
                        if txt:
                            await on_event(
                                EngineEvent(
                                    kind="text",
                                    role=role,
                                    cycle=cycle,
                                    message=txt[:300],
                                )
                            )
            elif etype == "result":
                final_message = str(ev.get("result") or "")
                cost = ev.get("total_cost_usd")
                if isinstance(cost, (int, float)):
                    turn_cost = float(cost)
                    await on_event(
                        EngineEvent(
                            kind="cost",
                            role=role,
                            cycle=cycle,
                            message=f"Turn completed (${turn_cost:.4f})",
                            cost_usd=turn_cost,
                        )
                    )

        rc = await proc.wait()
        if rc != 0 and proc.stderr is not None:
            err_txt = (await proc.stderr.read()).decode("utf-8", "replace").strip()
            if err_txt:
                await on_event(
                    EngineEvent(
                        kind="error",
                        role=role,
                        cycle=cycle,
                        message=err_txt[-500:],
                    )
                )
        return rc, final_message, turn_cost
    finally:
        if cancel_task:
            cancel_task.cancel()


async def run_mistry(
    *,
    task: str,
    workdir: pathlib.Path,
    on_event: EventCallback,
    model: str = DEFAULT_MODEL,
    timeout_sec: int | None = None,
    enable_judge: bool = True,
    cancel_event: asyncio.Event | None = None,
) -> tuple[bool, str, float]:
    """Runs Mistry Solver -> Fresh Hard-Gate Judge -> Resume-Fix loop."""
    node_bin = find_node_bin()
    cli_js = find_cli_js()
    workdir = workdir.resolve()
    started = time.monotonic()
    total_cost = 0.0

    def time_left() -> int | None:
        if timeout_sec is None:
            return None
        return max(0, int(timeout_sec - (time.monotonic() - started)))

    with tempfile.TemporaryDirectory(prefix="mistry-") as tmp:
        root = pathlib.Path(tmp)
        s_home = root / "solver"
        s_cfg = s_home / ".claude"
        s_cfg.mkdir(parents=True, exist_ok=True)
        _seed_claude_credentials(s_cfg)
        solver_sid = str(uuid.uuid4())

        await on_event(
            EngineEvent(
                kind="stage",
                role="solver",
                cycle=0,
                message="Stage 1: Engineering Solver started",
            )
        )

        rc, solver_msg, cost = await _run_claude_turn(
            node_bin=node_bin,
            cli_js=cli_js,
            role="solver",
            cycle=0,
            workdir=workdir,
            role_home=s_home,
            role_cfg=s_cfg,
            sys_prompt=SOLVER_SYSTEM_PROMPT.format(workdir=str(workdir)),
            prompt_text=task,
            model=model,
            timeout_sec=time_left(),
            enable_verify_optimize=True,
            on_event=on_event,
            session_id=solver_sid,
            cancel_event=cancel_event,
        )
        total_cost += cost

        if rc != 0 or (cancel_event and cancel_event.is_set()):
            await on_event(
                EngineEvent(
                    kind="done",
                    role="solver",
                    cycle=0,
                    passed=False,
                    cost_usd=total_cost,
                    message=solver_msg or f"Solver exited with code {rc}",
                )
            )
            return False, solver_msg, total_cost

        passed = not enable_judge
        if enable_judge:
            cycle = 0
            while not (cancel_event and cancel_event.is_set()):
                cycle += 1
                left = time_left()
                if left is not None and left < MIN_JUDGE_BUDGET_SEC:
                    await on_event(
                        EngineEvent(
                            kind="stage",
                            role=f"judge-{cycle}",
                            cycle=cycle,
                            message=f"Time guard reached ({left}s left); stopping judge loop.",
                        )
                    )
                    break

                j_home = root / f"judge_{cycle}"
                j_cfg = j_home / ".claude"
                j_cfg.mkdir(parents=True, exist_ok=True)
                _seed_claude_credentials(j_cfg)

                await on_event(
                    EngineEvent(
                        kind="stage",
                        role=f"judge-{cycle}",
                        cycle=cycle,
                        message=f"Stage 2: Hard-Gate Reviewing Engineer (Cycle #{cycle})",
                    )
                )

                j_rc, j_msg, j_cost = await _run_claude_turn(
                    node_bin=node_bin,
                    cli_js=cli_js,
                    role=f"judge-{cycle}",
                    cycle=cycle,
                    workdir=workdir,
                    role_home=j_home,
                    role_cfg=j_cfg,
                    sys_prompt=JUDGE_SYSTEM_PROMPT.format(workdir=str(workdir)),
                    prompt_text=build_judge_prompt(task, solver_msg, cycle),
                    model=model,
                    timeout_sec=time_left(),
                    enable_verify_optimize=False,
                    on_event=on_event,
                    cancel_event=cancel_event,
                )
                total_cost += j_cost

                if j_rc != 0 or not j_msg:
                    break

                passed, feedback = parse_judge_verdict(j_msg)
                await on_event(
                    EngineEvent(
                        kind="verdict",
                        role=f"judge-{cycle}",
                        cycle=cycle,
                        passed=passed,
                        message=feedback,
                    )
                )
                if passed:
                    break

                await on_event(
                    EngineEvent(
                        kind="stage",
                        role=f"solver-fix-{cycle}",
                        cycle=cycle,
                        message=f"Stage 3: Resuming Solver to fix Cycle #{cycle} failures",
                    )
                )

                f_rc, f_msg, f_cost = await _run_claude_turn(
                    node_bin=node_bin,
                    cli_js=cli_js,
                    role=f"solver-fix-{cycle}",
                    cycle=cycle,
                    workdir=workdir,
                    role_home=s_home,
                    role_cfg=s_cfg,
                    sys_prompt=SOLVER_SYSTEM_PROMPT.format(workdir=str(workdir)),
                    prompt_text=build_resume_fix_prompt(feedback, cycle),
                    model=model,
                    timeout_sec=time_left(),
                    enable_verify_optimize=False,
                    on_event=on_event,
                    resume_id=solver_sid,
                    cancel_event=cancel_event,
                )
                total_cost += f_cost
                if f_msg:
                    solver_msg = f_msg
                if f_rc != 0:
                    break

        await on_event(
            EngineEvent(
                kind="done",
                role="mistry",
                cycle=0,
                passed=passed,
                cost_usd=total_cost,
                message=solver_msg,
            )
        )
        return passed, solver_msg, total_cost
