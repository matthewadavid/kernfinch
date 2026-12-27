"""Run editorial briefs with a real agent over MCP and report what succeeded.

Each run gets a fresh project folder and a headless `claude -p` session that can use only
the Kernfinch MCP server. Afterwards the brief's checker inspects the actual outcome.

    ./dev python tools/agent_eval/run.py --list
    ./dev python tools/agent_eval/run.py --oracle            # prove the checkers, no model
    ./dev python tools/agent_eval/run.py fix-typo two-columns --runs 2 --budget 0.50

Results go to a new folder under output/agent-eval/ (results.json and summary.md).
Running briefs with a model spends API credit: --budget caps each session.
"""

import argparse
import json
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from briefs import BRIEFS, ROOT, tip  # noqa: E402

SYSTEM = (
    "You are laying out a publication using only the Kernfinch MCP tools. Work until the "
    "request is complete, checking your result with the tools. {extra}"
)
DOCUMENT_NOTE = (
    "The document is preloaded as 'source'. When you are done, end your reply with a line "
    "'FINAL: <revision>' naming the revision of the finished document."
)
EDITION_NOTE = "The book project is preloaded; change it with the edition tools."


def mcp_config(brief, work):
    if brief.kind == "document":
        args = ["mcp", "--source", str(work / "doc.json")]
    else:
        args = ["mcp", "--edition-root", str(work / "edition"), "--no-history"]
    return {"mcpServers": {"kernfinch": {"command": str(ROOT / "kernfinch"), "args": args}}}


def session(brief, work, model, budget, timeout):
    config = work / ".mcp-eval.json"
    config.write_text(json.dumps(mcp_config(brief, work)), encoding="utf-8", newline="\n")
    extra = DOCUMENT_NOTE if brief.kind == "document" else EDITION_NOTE
    command = [
        "claude",
        "-p",
        brief.prompt,
        "--append-system-prompt",
        SYSTEM.format(extra=extra),
        "--mcp-config",
        str(config),
        "--strict-mcp-config",
        "--tools",
        "",
        "--allowedTools",
        "mcp__kernfinch",
        "--output-format",
        "stream-json",
        "--verbose",
        "--no-session-persistence",
        "--max-budget-usd",
        str(budget),
    ]
    if model:
        command += ["--model", model]
    started = time.monotonic()
    try:
        done = subprocess.run(
            command,
            cwd=work,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            encoding="utf-8",
        )
        stream, stderr = done.stdout, done.stderr
    except subprocess.TimeoutExpired as exc:
        stream, stderr = (exc.stdout or b"").decode(errors="replace"), "timeout"
    (work / "transcript.jsonl").write_text(stream, encoding="utf-8", newline="\n")
    return summarize(stream, stderr, time.monotonic() - started)


def summarize(stream, stderr, seconds):
    calls, errors, final, result = [], Counter(), None, {}
    pending = {}
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") or {}
        for block in message.get("content") or [] if isinstance(message, dict) else []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "tool_use":
                name = block["name"].removeprefix("mcp__kernfinch__")
                calls.append(name)
                pending[block["id"]] = name
            if block.get("type") == "tool_result" and block.get("is_error"):
                text = block.get("content")
                if isinstance(text, list):
                    text = " ".join(c.get("text", "") for c in text if isinstance(c, dict))
                code = re.search(r'"code":\s*"([\w-]+)"', str(text))
                errors[
                    f"{pending.get(block.get('tool_use_id'), '?')}:{code[1] if code else 'text'}"
                ] += 1
        if event.get("type") == "result":
            result = event
    text = result.get("result") or ""
    found = re.findall(r"FINAL:\s*`?([0-9a-f]{64})", text)
    final = found[-1] if found else None
    return {
        "finished": result.get("subtype") == "success",
        "stop": result.get("subtype") or ("no result: " + stderr.strip()[-200:]),
        "turns": result.get("num_turns"),
        "cost_usd": result.get("total_cost_usd"),
        "seconds": round(seconds, 1),
        "tool_calls": len(calls),
        "tools": dict(Counter(calls)),
        "tool_errors": dict(errors),
        "final_revision": final,
        "answer": text[-600:],
    }


def evaluate(brief, work, final=None):
    try:
        doc = tip(work, final) if brief.kind == "document" else None
        failures = brief.check(work, doc)
    except Exception as exc:  # noqa: BLE001 - report checker crashes, do not abort the run
        failures = [f"checker error: {type(exc).__name__}: {exc}"]
    return failures


def report(results, out):
    lines = ["# Agent evaluation", ""]
    by = {}
    for r in results:
        by.setdefault(r["brief"], []).append(r)
    total = sum(r["passed"] for r in results)
    lines.append(f"{total} of {len(results)} runs passed.")
    cost = sum(r.get("cost_usd") or 0 for r in results)
    if cost:
        lines.append(f"Total cost ${cost:.2f}.")
    lines += [
        "",
        "| Brief | Passed | Avg tool calls | Avg cost | Tool errors |",
        "|---|---|---|---|---|",
    ]
    for name, rs in by.items():
        errs = Counter()
        for r in rs:
            errs.update(r.get("tool_errors", {}))
        calls = [r["tool_calls"] for r in rs if "tool_calls" in r]
        costs = [r["cost_usd"] for r in rs if r.get("cost_usd") is not None]
        cells = [
            name,
            f"{sum(r['passed'] for r in rs)}/{len(rs)}",
            f"{sum(calls) / len(calls):.1f}" if calls else "–",
            f"${sum(costs) / len(costs):.2f}" if costs else "–",
            ", ".join(f"{k} ×{v}" for k, v in errs.most_common()) or "none",
        ]
        lines.append("| " + " | ".join(cells) + " |")
    failed = [r for r in results if not r["passed"]]
    if failed:
        lines += ["", "## Failures", ""]
        for r in failed:
            lines.append(f"- **{r['brief']}** run {r['run']}: {'; '.join(r['failures'])}")
            if r.get("stop") and r["stop"] != "success":
                lines.append(f"  - session ended: {r['stop']}")
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    (out / "results.json").write_text(
        json.dumps(results, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return "\n".join(lines)


def main(argv=None):
    cli = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    cli.add_argument("briefs", nargs="*", help="Brief names or tags. Default: all")
    cli.add_argument("--list", action="store_true", help="List briefs and exit")
    cli.add_argument(
        "--oracle", action="store_true", help="Apply known solutions instead of an agent"
    )
    cli.add_argument("--runs", type=int, default=1, help="Runs per brief")
    cli.add_argument("--model", help="Model for the agent, e.g. sonnet or opus")
    cli.add_argument("--budget", type=float, default=1.0, help="Maximum USD per session")
    cli.add_argument("--timeout", type=int, default=900, help="Seconds per session")
    cli.add_argument("--out", type=Path, help="Results folder (default: output/agent-eval/<time>)")
    cli.add_argument("--keep", action="store_true", help="Keep each run's project folder")
    args = cli.parse_args(argv)
    if args.list:
        for b in BRIEFS:
            print(f"{b.name:22} {b.kind:9} {','.join(b.tags):20} {b.prompt[:70]}")
        return 0
    chosen = [
        b
        for b in BRIEFS
        if not args.briefs or b.name in args.briefs or set(b.tags) & set(args.briefs)
    ]
    if not chosen:
        cli.error("No brief matches")
    if not args.oracle and not shutil.which("claude"):
        cli.error("The claude CLI is needed to run agent sessions")
    out = (
        args.out or ROOT / "output/agent-eval" / datetime.now().strftime("%Y%m%d-%H%M%S")
    ).resolve()
    out.mkdir(parents=True, exist_ok=False)
    results = []
    for brief in chosen:
        for n in range(1, args.runs + 1):
            work = out / "runs" / f"{brief.name}-{n}"
            work.mkdir(parents=True)
            brief.setup(work)
            if args.oracle:
                brief.oracle(work)
                info = {"stop": "oracle"}
            else:
                print(f"{brief.name} run {n}…", file=sys.stderr, flush=True)
                info = session(brief, work, args.model, args.budget, args.timeout)
                if info["turns"] is None and info["tool_calls"] == 0:
                    # The session never started: a setup problem, not an agent failure.
                    sys.exit(f"Session did not start: {info['stop']}")
            failures = evaluate(brief, work, info.get("final_revision"))
            results.append(
                {
                    "brief": brief.name,
                    "run": n,
                    "passed": not failures,
                    "failures": failures,
                    **info,
                }
            )
            print(
                f"  {'pass' if not failures else 'FAIL'} {'; '.join(failures)}",
                file=sys.stderr,
                flush=True,
            )
            if (work / "transcript.jsonl").is_file():
                (out / "transcripts").mkdir(exist_ok=True)
                shutil.copy(work / "transcript.jsonl", out / "transcripts" / f"{work.name}.jsonl")
            if not args.keep and not failures:
                shutil.rmtree(work)
    print(report(results, out))
    print(f"\nResults: {out}", file=sys.stderr)
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
