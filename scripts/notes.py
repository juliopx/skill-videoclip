#!/usr/bin/env python3
"""Notes the user leaves in the viewer, from the command line (for the agent that generates and edits).

  python3 scripts/notes.py pending              unhandled notes, oldest first
  python3 scripts/notes.py all                  every note, with its answer
  python3 scripts/notes.py answer <id> "..."    saves the answer and marks the note as handled
  python3 scripts/notes.py handle <id> [...]    marks notes as handled without answering

Shares the file (the project's viewer/notes.json), the lock and the atomic write with the server (viewer_server.py).
Project root: --root, VIDEOCLIP_ROOT or the current folder (common.root).
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import viewer_server as vs  # noqa: E402

VERDICT_LABEL = {"ok": "OK", "change": "CHANGE", None: "no verdict"}


def format_note(note: dict) -> str:
    head = [note.get("id", "?"), note.get("date", ""), note.get("key", ""),
            VERDICT_LABEL.get(note.get("verdict"), str(note.get("verdict")))]
    if note.get("file"):
        head.append("file=" + note["file"])
    if not note.get("handled"):
        head.append("PENDING")
    lines = ["  ".join(head)]
    if note.get("text"):
        lines += ["    " + line for line in note["text"].splitlines()]
    if note.get("answer"):
        lines += ["    -> Answer: " + line for line in note["answer"].splitlines()[:1]]
        lines += ["       " + line for line in note["answer"].splitlines()[1:]]
    return "\n".join(lines)


def by_date(notes: list[dict]) -> list[dict]:
    return sorted((n for n in notes if isinstance(n, dict)), key=lambda n: n.get("date", ""))


def list_notes(root: Path, pending_only: bool) -> str:
    notes = [n for n in by_date(vs.read_notes(root)) if not (pending_only and n.get("handled"))]
    if not notes:
        return "No pending notes." if pending_only else "No notes."
    return "\n\n".join(format_note(n) for n in notes)


def main(argv: list[str] | None = None, root: Path | None = None, out=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    root = root or vs.ROOT
    out = out or sys.stdout
    try:
        if argv[:1] == ["pending"] and len(argv) == 1:
            print(list_notes(root, True), file=out)
        elif argv[:1] == ["all"] and len(argv) == 1:
            print(list_notes(root, False), file=out)
        elif argv[:1] == ["answer"] and len(argv) == 3:
            note = vs.answer_note(root, argv[1], argv[2])
            print("Answered:\n" + format_note(note), file=out)
        elif argv[:1] == ["handle"] and len(argv) >= 2:
            for note in vs.handle_notes(root, argv[1:]):
                print("Handled: " + note["id"], file=out)
        else:
            print(__doc__, file=sys.stderr)
            return 2
    except vs.NoteError as e:
        print(f"Error: {e.message}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
