#!/usr/bin/env python3
"""Zrzut transkryptu sesji OpenCode do postaci przyjaznej destylacji RAG.

Read-only SQLite (~/.local/share/opencode/opencode.db). Reasoning pomijany,
wywołania narzędzi zwinięte do jedynoliniowych markerów (chyba że --full-tools),
lekki scrubbing typowych sekretów (Bearer/sk-/password=/długie bloby).
To nadal SUROWY materiał — ostateczny filtr sekretów i polityka
"lokalizacja zamiast wartości" należą do agenta destylującego.

Użycie:
  fetch_transcript.py <ses_...> [--max-chars N] [--full-tools]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys

DB_DEFAULT = os.path.expanduser("~/.local/share/opencode/opencode.db")

REDACT = [
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{12,}"), "Bearer [redacted]"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"), "[redacted-key]"),
    (re.compile(r"(?i)((?:password|passwd|secret|token|api[_-]?key)[\"']?\s*[:=]\s*[\"']?)[^\s\",}&]{6,}"),
     r"\1[redacted]"),
    (re.compile(r"\b[A-Za-z0-9+/=_\-]{64,}\b"), "[redacted-blob]"),
]


def scrub(t: str) -> str:
    for rx, rep in REDACT:
        t = rx.sub(rep, t)
    return t


def main() -> int:
    ap = argparse.ArgumentParser(description="OpenCode session transcript for RAG distillation")
    ap.add_argument("session_id")
    ap.add_argument("--max-chars", type=int, default=60000)
    ap.add_argument("--full-tools", action="store_true",
                    help="dołącz inputy narzędzi (skrócone do 800 znaków) zamiast samych markerów")
    ap.add_argument("--db", default=os.environ.get("OPENCODE_DB", DB_DEFAULT))
    a = ap.parse_args()

    if not os.path.exists(a.db):
        print(f"DB not found: {a.db}", file=sys.stderr)
        return 2
    con = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    s = con.execute("SELECT id, title, directory, time_created FROM session_v2 WHERE id = ?",
                    (a.session_id,)).fetchone()
    if s is None:
        # allow unambiguous prefixes
        cands = con.execute("SELECT id, title FROM session_v2 WHERE id LIKE ?",
                            (a.session_id + "%",)).fetchall()
        if len(cands) == 1:
            s = con.execute("SELECT id, title, directory, time_created FROM session_v2 WHERE id = ?",
                            (cands[0]["id"],)).fetchone()
        else:
            print(f"session '{a.session_id}' not found ({len(cands)} prefix matches)", file=sys.stderr)
            return 2

    roles = {m["id"]: m["type"] for m in con.execute(
        "SELECT id, type FROM session_message WHERE session_id = ?", (s["id"],))}

    out = [f"# session {s['id']}\n# title: {s['title']}\n# directory: {s['directory']}"]
    total = 0
    truncated = False
    cur = con.execute(
        "SELECT message_id, type, data FROM session_part WHERE session_id = ? "
        "ORDER BY time_created, ordinal", (s["id"],))
    for p in cur:
        try:
            d = json.loads(p["data"])
        except Exception:
            continue
        role = roles.get(p["message_id"], "?")
        if p["type"] == "text":
            t = (d.get("text") or "").strip()
            if not t:
                continue
            line = f"[{role}] {scrub(t)}"
        elif p["type"] == "tool":
            name = d.get("name", "?")
            status = ((d.get("state") or {}).get("status")) or "?"
            if a.full_tools:
                inp = json.dumps((d.get("state") or {}).get("input", {}), ensure_ascii=False)[:800]
                line = f"[{role}] <tool {name} ({status})> {scrub(inp)}"
            else:
                line = f"[{role}] <tool {name} — {status}>"
        else:
            continue  # reasoning pomijany domyślnie
        if total + len(line) > a.max_chars:
            truncated = True
            break
        out.append(line)
        total += len(line)

    print("\n\n".join(out))
    if truncated:
        print(f"\n... [obcięto na {a.max_chars} znakach — podnieś --max-chars jeśli trzeba]",
              file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
