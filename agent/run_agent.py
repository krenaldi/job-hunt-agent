#!/usr/bin/env python3
"""Job search agent: researches open roles + industry news with Claude's web search
and writes a tailored markdown report.

Usage:
    python agent/run_agent.py [--focus "..."] [--max-roles 10] [--model claude-sonnet-5-5]
                              [--open-to-work] [--dry-run]

Env:
    ANTHROPIC_API_KEY   required (unless --dry-run)
    WEB_SEARCH_TOOL     optional, web search tool version (default web_search_20250305)
    MAX_SEARCHES        optional, cap on searches per run (default 25)
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
PROMPTS = ROOT / "prompts"
REPORTS = ROOT / "reports"

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_SEARCH_TOOL = "web_search_20250305"
MAX_CONTINUATIONS = 6  # how many times to resume after a pause_turn


def load_inputs() -> tuple[dict, str, str, str]:
    profile_text = (CONFIG / "profile.yml").read_text(encoding="utf-8")
    profile = yaml.safe_load(profile_text)
    resume = (CONFIG / "resume.md").read_text(encoding="utf-8")
    style = (CONFIG / "style_guide.md").read_text(encoding="utf-8")
    return profile, profile_text, resume, style


def build_prompts(args: argparse.Namespace, today: str) -> tuple[str, str]:
    profile, profile_text, resume, style = load_inputs()
    search = profile.get("search", {}) or {}
    comp = profile.get("compensation", {}) or {}

    system = (PROMPTS / "system.md").read_text(encoding="utf-8").format(
        name=profile.get("name", "the candidate"),
        today=today,
        posted_within_days=search.get("posted_within_days", 30),
        min_base_usd=int(comp.get("min_base_usd", 0)),
        profile_yaml=profile_text.strip(),
        resume_md=resume.strip(),
        style_md=style.strip(),
    )
    task = (PROMPTS / "task.md").read_text(encoding="utf-8").format(
        max_roles=args.max_roles or search.get("max_roles", 10),
        focus=args.focus.strip() or "(none)",
        open_to_work="yes" if args.open_to_work else "no",
        today=today,
    )
    return system, task


def run_claude(system: str, task: str, model: str) -> tuple[str, list[tuple[str, str]], dict]:
    import anthropic  # imported here so --dry-run works without the SDK

    client = anthropic.Anthropic()
    tools = [{
        "type": os.environ.get("WEB_SEARCH_TOOL", DEFAULT_SEARCH_TOOL),
        "name": "web_search",
        "max_uses": int(os.environ.get("MAX_SEARCHES", "25")),
        "user_location": {
            "type": "approximate",
            "country": "US",
            "region": "New Jersey",
            "timezone": "America/New_York",
        },
    }]

    messages: list[dict] = [{"role": "user", "content": task}]
    content_blocks: list = []
    usage = {"input_tokens": 0, "output_tokens": 0, "web_search_requests": 0}

    for attempt in range(MAX_CONTINUATIONS + 1):
        # Streaming avoids HTTP timeouts on long, search-heavy runs.
        with client.messages.stream(
            model=model,
            max_tokens=16000,
            system=system,
            tools=tools,
            messages=messages,
        ) as stream:
            msg = stream.get_final_message()

        content_blocks.extend(msg.content)
        usage["input_tokens"] += msg.usage.input_tokens
        usage["output_tokens"] += msg.usage.output_tokens
        stu = getattr(msg.usage, "server_tool_use", None)
        if stu is not None:
            usage["web_search_requests"] += getattr(stu, "web_search_requests", 0) or 0

        print(f"[agent] turn {attempt + 1}: stop_reason={msg.stop_reason}", file=sys.stderr)
        if msg.stop_reason == "pause_turn":
            # Server-side search loop paused; send the partial turn back to continue.
            messages = [
                {"role": "user", "content": task},
                {"role": "assistant", "content": [b.model_dump(exclude_none=True) for b in content_blocks]},
            ]
            continue
        if msg.stop_reason == "max_tokens":
            print("[agent] warning: hit max_tokens; report may be truncated", file=sys.stderr)
        break

    text_parts: list[str] = []
    sources: dict[str, str] = {}
    for block in content_blocks:
        if getattr(block, "type", None) != "text":
            continue
        text_parts.append(block.text)
        for c in getattr(block, "citations", None) or []:
            url = getattr(c, "url", None)
            if url and url not in sources:
                sources[url] = getattr(c, "title", None) or url

    report = "".join(text_parts).strip()
    # Drop any preamble Claude wrote before the report heading.
    idx = report.find("# Job Search Report")
    if idx > 0:
        report = report[idx:]
    return report, list(sources.items()), usage


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--focus", default="", help="Extra focus for this run, e.g. 'design systems at SaaS companies'")
    p.add_argument("--max-roles", type=int, default=0, help="Override max roles from profile.yml")
    p.add_argument("--model", default=os.environ.get("CLAUDE_MODEL") or DEFAULT_MODEL)
    p.add_argument("--open-to-work", action="store_true", help="Let the LinkedIn post mention you're open to roles")
    p.add_argument("--dry-run", action="store_true", help="Print the prompts and exit without calling the API")
    args = p.parse_args()

    now = dt.datetime.now(dt.timezone.utc).astimezone()
    today = now.strftime("%A, %B %d, %Y")
    system, task = build_prompts(args, today)

    if args.dry_run:
        print("=== SYSTEM ===\n" + system + "\n\n=== TASK ===\n" + task)
        return 0

    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set. Add it as a repository secret.", file=sys.stderr)
        return 1

    report, sources, usage = run_claude(system, task, args.model)
    if not report:
        print("The model returned no report text.", file=sys.stderr)
        return 1

    if sources:
        report += "\n\n---\n## Sources\n" + "\n".join(f"- [{t}]({u})" for u, t in sources)
    report += (
        f"\n\n<sub>Generated {now:%Y-%m-%d %H:%M %Z} · model `{args.model}` · "
        f"{usage['web_search_requests']} web searches · "
        f"{usage['input_tokens']:,} in / {usage['output_tokens']:,} out tokens</sub>\n"
    )

    REPORTS.mkdir(exist_ok=True)
    out = REPORTS / f"{now:%Y-%m-%d-%H%M}-job-search.md"
    out.write_text(report, encoding="utf-8")
    (REPORTS / "latest.md").write_text(report, encoding="utf-8")
    print(f"[agent] wrote {out.relative_to(ROOT)}", file=sys.stderr)

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report)
    if gh_out := os.environ.get("GITHUB_OUTPUT"):
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"report_path={out.relative_to(ROOT)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
