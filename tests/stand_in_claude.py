"""Stands in for Claude Code in the demo server with `--new-commits`: it does what Claude would with the made-up pull request.

The demo runs it as the app would run `claude`. It makes the guide again, brings it up to date, and answers questions about it,
each with what is in guide_case.py, after a few seconds, and leaves a transcript as Claude Code does. It reads nothing but
that, asks nobody anything, and costs nothing.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.guide_case import INTERACTIVE, INTERACTIVE_ANSWER, STEPS, answer, updated, write_guide  # noqa: E402

MODEL = "claude-opus-5-6"


def main(arguments: list[str]) -> int:
    if "-p" not in arguments:
        if measured := re.search(r"Write the new one to (\S+\.measured\.html)", " ".join(arguments)):
            Path(measured[1]).write_text(INTERACTIVE + "<p>From running `remembered` on six libraries.</p>")
            print("This is the demo. It wrote the interactive again, as though it had run something.")
        print("This is the demo, and Claude is not in it. Press Enter to leave.")
        sys.stdin.readline()
        return 0
    session = arguments[arguments.index("--resume" if "--resume" in arguments else "--session-id") + 1]
    tree = Path(json.loads(arguments[arguments.index("--settings") + 1])["permissions"]["additionalDirectories"][0])
    prompt = sys.stdin.read()
    say({"type": "system", "subtype": "init", "model": MODEL})
    where = re.search(r"Write these in (guide/update-\d+)/", prompt)
    if where or prompt.startswith("Make a guide"):
        outline, steps = as_it_is_now(tree)
        if where is None:
            steps[1] = json.loads(json.dumps(STEPS[1]))
            for step in outline["steps"]:
                step.pop("keep", None)
            outline["steps"][0]["covers"] = [{"path": "libraries/lookup.py", "side": "new", "start": 1, "end": 8}]
        folder = Path(where[1] if where else "guide")
        for name, part in (("outline", {}), *((f"step-{number}", {number: step}) for number, step in sorted(steps.items()))):
            work(session, "Read", str(tree / "libraries" / "cache.py"))
            work(session, "Write", str(folder / f"{name}.json"))
            write_guide(folder, outline, part)
        text = "The guide is written."
    elif wanted := re.search(r"(?:Write it to|It is in) (interactive/[0-9a-f]{12}\.html)", prompt):
        work(session, "Read", str(tree / "libraries" / "cache.py"))
        work(session, "Write", wanted[1])
        Path(wanted[1]).write_text(INTERACTIVE if "asks for a change" not in prompt else INTERACTIVE.replace("Pick a library", "Changed. Pick a library"))
        text = INTERACTIVE_ANSWER
    else:
        work(session, "Read", str(tree / "libraries" / "cache.py"))
        text = answer(tree)
    message(session, [{"type": "text", "text": text}], "end_turn")
    say({"type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.0, "num_turns": 3, "result": text})
    return 0


def as_it_is_now(tree: Path) -> tuple[dict, dict[int, dict]]:
    """What there is to write of the pull request with both of its new commits: see demo_server.seed_new_commits."""
    outline, steps = updated(tree)
    outline["steps"].append({
        "n": 3, "was": None, "title": "Forgetting all of them", "why_here": "It uses what the step before it adds.", "tag": "",
        "covers": [{"path": "libraries/admin.py", "side": "new", "start": 1, "end": 8}],
    })
    outline["left_out"] = [{"path": "schema.sql", "side": side, "start": line, "end": line, "reason": "a comment"} for side, line in (("old", 1), ("new", 2))]
    steps[3] = {
        "n": 3, "explain": "One call empties the cache, for when the whole catalog is replaced.", "changed": "All of this is new.",
        "sources": [{"kind": "code", "ref": "libraries/admin.py:6"}],
        "places": [{"path": "libraries/admin.py", "side": "new", "start": 6, "end": 8, "note": "Forgets each library in turn."}],
        "whys": [], "diagram": None, "ask_author": [],
    }
    return outline, steps


def work(session: str, tool: str, path: str) -> None:
    message(session, [{"type": "tool_use", "id": f"t{time.monotonic_ns()}", "name": tool, "input": {"file_path": path}}], "tool_use")
    time.sleep(float(os.environ.get("STAND_IN_SECONDS") or 1.5))


def message(session: str, content: list[dict], stop: str) -> None:
    line = {
        "type": "assistant", "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"), "sessionId": session,
        "message": {"id": f"m{time.monotonic_ns()}", "model": MODEL, "content": content, "stop_reason": stop,
                    "usage": {"input_tokens": 2, "output_tokens": 4000, "cache_read_input_tokens": 300_000}},
    }
    say(line)
    kept = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "projects" / "demo" / f"{session}.jsonl"
    kept.parent.mkdir(parents=True, exist_ok=True)
    with kept.open("a", encoding="utf-8") as transcript:
        transcript.write(json.dumps(line) + "\n")


def say(line: dict) -> None:
    print(json.dumps(line), flush=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
