#!/usr/bin/env python3
"""local-rag CLI przez kanał mcpproxy (profil `rag`, streamable HTTP MCP).

Podkomendy:
  domains                          liczniki chunków/kandydatów per domena
  search QUERY [--domain D] [-n N] semantyczne wyszukiwanie (breadcrumbi w wyniku)
  stage PLIK_LUB_-                 wsadowe stage'owanie kandydatów z JSON
                                   (lista obiektów {content, domain?, source?,
                                   technologies?, repos?, mcp_servers?})
  list [--status S] [-n N]         kandydaci (domyślnie pending, max 10)
  decide ID approve|reject [NOTA]  decyzja człowieka (WYŁĄCZNIE na jawne polecenie)

Token: czytany ciszo z $MCP_TOKEN_FILE (domyślnie token klastera mcpproxy);
nigdy nie jest drukowany ani logowany. Endpoint: $RAG_MCP_URL.
Zależności: czysty stdlib (urllib) — zero instalacji.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request

URL = os.environ.get("RAG_MCP_URL", "https://mcpproxy.rmikl.pl/mcp/p/rag")
TOKEN_FILE = os.environ.get(
    "MCP_TOKEN_FILE",
    os.path.expanduser("~/.config/opencode/.secrets/mcpproxy-cluster-token"),
)
SERVER = "local-rag"
DOMAINS = ("homelab-core", "k8s-plajster", "proxmox", "network", "media", "home-assistant")


class RagClient:
    def __init__(self) -> None:
        with open(TOKEN_FILE) as f:
            self.tok = f.read().strip()
        if not self.tok:
            raise RuntimeError(f"empty token in {TOKEN_FILE}")
        self.sid: str | None = None
        self._rid = 0
        self._init()

    def post(self, payload: dict) -> str:
        req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="POST")
        req.add_header("Authorization", "Bearer " + self.tok)
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        if self.sid:
            req.add_header("mcp-session-id", self.sid)
        r = urllib.request.urlopen(req, timeout=120)
        self.sid = r.headers.get("mcp-session-id") or self.sid
        return r.read().decode(errors="replace")

    @staticmethod
    def parse(body: str) -> dict:
        try:
            return json.loads(body)
        except Exception:
            out = None
            for line in body.splitlines():
                if line.startswith("data:"):
                    try:
                        out = json.loads(line[5:].strip())
                    except Exception:
                        pass
            return out or {}

    def _next_id(self) -> int:
        self._rid += 1
        return self._rid

    def _init(self) -> None:
        self.post({"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize",
                   "params": {"protocolVersion": "2024-11-05", "capabilities": {},
                              "clientInfo": {"name": "rag-cli", "version": "1.0"}}})
        self.post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, tool: str, args: dict, write: bool = False):
        wrapper = "call_tool_write" if write else "call_tool_read"
        body = self.post({"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/call",
                          "params": {"name": wrapper,
                                     "arguments": {"name": f"{SERVER}:{tool}", "args": args}}})
        j = self.parse(body)
        res = j.get("result") or {}
        txt = "".join(str(c.get("text", "")) for c in res.get("content", []))
        sc = res.get("structuredContent") or {}
        val = sc.get("result")
        if val is None:
            try:
                val = json.loads(txt) if txt.strip() else None
            except Exception:
                val = txt or j
        if res.get("isError") or (isinstance(val, str) and val.lower().startswith("error")):
            raise RuntimeError(f"{tool}: {val}")
        return val


def cmd_domains(c: RagClient, _a) -> int:
    d = c.call("rag_domains", {})
    for dom, v in sorted(d.items()):
        print(f"{dom:<18} chunks={v['chunks']:<4} pending={v['pending_candidates']}")
    return 0


def cmd_search(c: RagClient, a) -> int:
    hits = c.call("rag_search", {"query": a.query, "domain": a.domain, "limit": a.limit})
    if not hits:
        print("(brak trafień)")
        return 0
    for h in hits:
        m = h.get("meta") or {}
        print(f"[{h['score']:.3f}] #{h['id']} ({h['domain']}) src={h.get('source','')}")
        print(f"    tech={m.get('technologies', [])} repos={m.get('repos', [])} mcp={m.get('mcp_servers', [])}")
        print(f"    {h['content'][:400]}")
        print()
    return 0


def cmd_stage(c: RagClient, a) -> int:
    raw = sys.stdin.read() if a.file in ("-", None) else open(a.file).read()
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list) or not data:
        print("stage: oczekuję niepistej listę obiektów albo pojedynczego obiektu JSON", file=sys.stderr)
        return 2
    if len(data) > 10:
        print("stage: policyjny limit 10 kandydatów na przegląd — podziel wsad", file=sys.stderr)
        return 2
    ok = fail = 0
    for i, item in enumerate(data, 1):
        content = (item.get("content") or "").strip()
        if not content:
            print(f"  [{i}] SKIP: puste content", file=sys.stderr)
            fail += 1
            continue
        dom = item.get("domain") or "homelab-core"
        if dom not in DOMAINS:
            print(f"  [{i}] SKIP: nieznana domena '{dom}' ({', '.join(DOMAINS)})", file=sys.stderr)
            fail += 1
            continue
        args = {
            "content": content,
            "domain": dom,
            "source": item.get("source") or "",
            "technologies": item.get("technologies") or [],
            "repos": item.get("repos") or [],
            "mcp_servers": item.get("mcp_servers") or [],
        }
        try:
            r = c.call("rag_stage", args, write=True)
            print(f"  [{i}] staged #{r['candidate_id']} ({dom}) — {content[:60]}...")
            ok += 1
        except Exception as e:
            print(f"  [{i}] FAIL: {e}", file=sys.stderr)
            fail += 1
    print(f"stage: {ok} ok, {fail} fail — pokaż użytkownikowi i czekaj na jawne decyzje")
    return 0 if ok else 1


def cmd_list(c: RagClient, a) -> int:
    rows = c.call("rag_list_candidates", {"status": a.status, "limit": min(a.limit, 10)})
    if not rows:
        print(f"(brak kandydatów: {a.status})")
        return 0
    for r in rows:
        m = r.get("meta") or {}
        print(f"#{r['id']} [{r['status']}] ({r['domain']}) src={r.get('source','')}")
        print(f"    tech={m.get('technologies', [])} repos={m.get('repos', [])} mcp={m.get('mcp_servers', [])}")
        print(f"    {r['content'][:200]}")
        print()
    return 0


def cmd_decide(c: RagClient, a) -> int:
    if a.decision not in ("approve", "reject"):
        print("decyzja musi być approve|reject", file=sys.stderr)
        return 2
    r = c.call("rag_decide", {"candidate_id": a.candidate_id, "decision": a.decision,
                              "note": a.note or ""}, write=True)
    print(f"#{r['candidate_id']} -> {r['status']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="local-rag through mcpproxy (proxy channel)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("domains").set_defaults(fn=cmd_domains)

    p = sub.add_parser("search")
    p.add_argument("query")
    p.add_argument("--domain", default=None)
    p.add_argument("-n", "--limit", type=int, default=5)
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("stage")
    p.add_argument("file", nargs="?", default="-", help="JSON plik albo '-' dla stdin")
    p.set_defaults(fn=cmd_stage)

    p = sub.add_parser("list")
    p.add_argument("--status", default="pending", choices=("pending", "approved", "rejected"))
    p.add_argument("-n", "--limit", type=int, default=10)
    p.set_defaults(fn=cmd_list)

    p = sub.add_parser("decide")
    p.add_argument("candidate_id", type=int)
    p.add_argument("decision", choices=("approve", "reject"))
    p.add_argument("note", nargs="?", default="")
    p.set_defaults(fn=cmd_decide)

    a = ap.parse_args()
    try:
        client = RagClient()
    except Exception as e:
        print(f"init fail: {type(e).__name__}: {e}", file=sys.stderr)
        return 3
    try:
        return a.fn(client, a)
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code} od proxy ({URL}) — token/profil? Zgłoś operatorowi, nie obejście.",
              file=sys.stderr)
        return 4
    except Exception as e:
        print(f"błąd: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
