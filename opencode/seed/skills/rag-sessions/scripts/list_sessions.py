#!/usr/bin/env python3
"""List OpenCode sessions, optionally filtered by profile/workspace.

Read-only against ~/.local/share/opencode/opencode.db (tables: session_v2,
session_message). A 'profile' maps to its workspace directory (no profile
column exists); known mappings live in PROFILE_DIRS below.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys

DB_DEFAULT = os.path.expanduser("~/.local/share/opencode/opencode.db")

# Convention: opencode profile name -> workspace directory.
PROFILE_DIRS = {
    "robert": os.path.expanduser("~/robert"),
}

# Candidate DB locations (profiles isolated via direnv XDG_DATA_HOME land in
# their workspace .data dir; the plain default lives under ~/.local/share).
DB_CANDIDATES = [
    os.path.expanduser("~/robert/.data/opencode/opencode.db"),
    os.path.expanduser("~/kamila/.data/opencode/opencode.db"),
    DB_DEFAULT,
]


def live_service_db() -> str | None:
    """Ask the running OpenCode service which DB file it has open."""
    try:
        out = subprocess.run(["opencode", "api", "get", "/api/info"],
                             capture_output=True, text=True, timeout=10)
        pid = str(json.loads(out.stdout).get("pid", ""))
    except Exception:
        return None
    if not pid.isdigit():
        return None
    lsof = shutil.which("lsof")
    if not lsof:
        return None
    try:
        r = subprocess.run([lsof, "-p", pid], capture_output=True, text=True, timeout=15)
    except Exception:
        return None
    hits = sorted({m.group(0) for m in re.finditer(r"/\S*opencode\S*\.db", r.stdout)})
    # prefer an existing, non-empty file
    for h in hits:
        if os.path.exists(h) and os.path.getsize(h) > 0:
            return h
    return None


def resolve_db(explicit: str | None) -> str:
    if explicit:
        return explicit
    env = os.environ.get("OPENCODE_DB")
    if env and os.path.exists(env):
        return env
    live = live_service_db()
    if live:
        return live
    for c in DB_CANDIDATES:
        if os.path.exists(c):
            return c
    return DB_DEFAULT


def ts(ms: int | None) -> str:
    if not ms:
        return "-"
    return datetime.datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M")


def short_model(raw: str | None) -> str:
    if not raw:
        return "-"
    try:
        m = json.loads(raw)
        mid = m.get("id") or m.get("modelID") or ""
        prov = (m.get("providerID") or "")[:12]
        return f"{mid} ({prov})" if prov else str(mid)[:32]
    except Exception:
        return raw[:32]


def main() -> int:
    ap = argparse.ArgumentParser(description="List OpenCode sessions per profile/workspace")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--profile", help=f"profile name (known: {', '.join(PROFILE_DIRS)})")
    g.add_argument("--directory", help="match session directory by prefix")
    ap.add_argument("--limit", type=int, default=20)
    ap.add_argument("--json", action="store_true", dest="as_json")
    ap.add_argument("--include-archived", action="store_true")
    ap.add_argument("--db", default=None,
                    help="ścieżka do bazy (domyślnie: auto — live service przez lsof, "
                         "$OPENCODE_DB, potem kandydaci per-profil i default)")
    args = ap.parse_args()

    args.db = resolve_db(args.db)
    if not os.path.exists(args.db):
        print(f"DB not found: {args.db}", file=sys.stderr)
        return 2
    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row

    where: list[str] = []
    params: list = []
    if args.profile:
        d = PROFILE_DIRS.get(args.profile)
        if not d:
            print(f"unknown profile '{args.profile}'; known: {', '.join(PROFILE_DIRS)}. "
                  f"Use --directory for arbitrary workspaces.", file=sys.stderr)
            return 2
        where.append("s.directory = ?")
        params.append(d)
    elif args.directory:
        where.append("s.directory LIKE ?")
        params.append(args.directory.rstrip("/") + "%")
    if not args.include_archived:
        where.append("s.time_archived IS NULL")

    q = ("SELECT s.id, s.title, s.directory, s.agent, s.model, s.time_created, s.time_updated, "
         "(SELECT COUNT(*) FROM session_message m WHERE m.session_id = s.id) AS msgs "
         "FROM session_v2 s")
    if where:
        q += " WHERE " + " AND ".join(where)
    q += " ORDER BY s.time_updated DESC LIMIT ?"
    params.append(max(1, args.limit))
    rows = [dict(r) for r in con.execute(q, params)]

    if not rows and not args.as_json:
        dirs = [r["directory"] for r in con.execute(
            "SELECT DISTINCT directory FROM session_v2 ORDER BY directory")]
        print("(no sessions matched)", file=sys.stderr)
        print("distinct directories in DB:", file=sys.stderr)
        for d in dirs:
            print(f"  {d}", file=sys.stderr)

    if args.as_json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0

    if not rows:
        return 1
    print(f"{'ID':<26} {'MOD':<14} {'MSGS':>4}  {'TITLE':<44} DIR")
    for r in rows:
        print(f"{r['id']:<26} {ts(r['time_updated']):<14} {r['msgs']:>4}  "
              f"{(r['title'] or '(bez tytułu)')[:44]:<44} {r['directory']}")
        print(f"{'':<26} agent={r['agent'] or '-'} model={short_model(r['model'])} "
              f"created={ts(r['time_created'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
