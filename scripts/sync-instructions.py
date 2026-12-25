#!/usr/bin/env python3
"""Write the standing instructions into the global instruction file of each agent.

The text is instructions.md of this repository, followed by the *.md files in
~/.config/agent-tools/instructions/ in the order of their names. This
repository is public, so rules that name people or machines belong there.

The text goes between two marker lines. Everything else in the file stays as it
is, and an agent whose folder does not exist is skipped. Cursor is missing
because it keeps its user rules in its settings, not in a file.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
HOME = Path.home()
PRIVATE = HOME / ".config" / "agent-tools" / "instructions"
TARGETS = {
    "claude": HOME / ".claude" / "CLAUDE.md",
    "codex": HOME / ".codex" / "AGENTS.md",
    "opencode": HOME / ".config" / "opencode" / "AGENTS.md",
    "pi": HOME / ".pi" / "agent" / "AGENTS.md",
    "antigravity": HOME / ".gemini" / "AGENTS.md",
}
START = "<!-- agent-tools: start"
END = "<!-- agent-tools: end -->"


def block() -> str:
    sources = [REPO / "instructions.md", *sorted(PRIVATE.glob("*.md"))]
    texts = [source.read_text(encoding="utf-8").strip() for source in sources]
    text = "\n\n".join(text for text in texts if text).replace("<agent-tools>", str(REPO))
    return f"{START}. {Path(__file__).name} replaces this block, so do not edit it here. -->\n{text}\n{END}"


def merge(old: str, new: str) -> str:
    """Put the block in place of the old one, or at the end."""
    if START not in old and END not in old:
        gap = "\n" if old.endswith("\n") else "\n\n" if old else ""
        return f"{old}{gap}{new}\n"
    before, _, rest = old.partition(START)
    _, end, after = rest.partition(END)
    if not end or START in rest or END in after:
        raise ValueError("the marker lines are damaged; repair or remove them")
    return before + new + after


def write(path: Path, text: str) -> None:
    path = path.resolve()  # replace the file, not a link to it
    handle, name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as file:
            file.write(text)
        if path.exists():
            shutil.copymode(path, name)
        os.replace(name, path)
    except BaseException:
        os.unlink(name)
        raise


def main() -> int:
    try:
        new = block()
    except (OSError, ValueError) as error:
        sys.exit(f"error: {error}")
    failed = False
    for agent, path in TARGETS.items():
        if not path.parent.is_dir():
            continue
        try:
            old = ""
            if path.exists():
                with open(path, encoding="utf-8", newline="") as file:
                    old = file.read()
            merged = merge(old, new)
            if merged != old:
                write(path, merged)
            print(f"  [{agent}] instructions ({'ok' if merged == old else 'updated'})")
        except (OSError, ValueError) as error:
            failed = True
            print(f"  [{agent}] {path}: {error}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
