---
name: rag-session-distill
description: Zamienia transkrypt sesji OpenCode (wybranej per profil przez skill rag-sessions) w kandydatów wiedzy łatwych do przyswojenia przez RAG i stage'uje ich przez backend local-rag (kanał proxy mcpproxy). Workflow rag-writer stage -> show -> jawna akceptacja -> decide.
---

# Sesja OpenCode → wiedza RAG

## Kiedy używać
Gdy trwałe fakty ze zakończonej sesji/testu mają wejść do bazy wiedzy homelabu
(`local-rag`: pgvector + embeddings bge-m3, dostęp przez proxy mcpproxy profil `rag`).
Źródłową sesję wybieramy skill-em `rag-sessions` albo użytkownik podaje id `ses_…`.

## Przepływ (twarde zasady z AGENTS.md — bez obiejdowania)
1. **Transkrypt**: `python3 scripts/fetch_transcript.py <ses_...>` — read-only SQLite,
   reasoningu pomija, tool-e zwija do markerów, lekki scrubbing sekretów, limit 60k znaków.
2. **Destyluj** — wyciągaj TYLKO trwałe fakty: decyzje z uzasadnieniem, root cause,
   prawdy konfiguracyjne, hacki/gotcha, adresy/ścieżki/wersje/git-sha.
   NIE: bełt czatu, przemijający stan, sekrety/tokeny/surowe logi
   (zasada: lokalizacja dostępu zamiast wartości sekreta).
3. **Jeden fakt = jeden kandydat**, samowystarczalność treści (podmiot, wersja, data;
   bez zaimków typu „to"), polski język + angielska terminologia techniczna.
4. **Breadcrumbи (meta — obowiązkowe)**: `technologies[]`, `repos[]` w formacie `repo@ścieżka`,
   `mcp_servers[]`; `domain` z: homelab-core, k8s-plajster, proxmox, network, media,
   home-assistant; `source` = `opencode-session:<sid>:<slug-title>`.
5. **Deduplikacja**: przed stagediem `python3 scripts/rag.py search "<rdzeń faktu>"` —
   mocne trafienie (score > ~0.7) → rozważ skip/rozszerzenie zamiast duplikatu.
6. **Stage wsadowo**: plik JSON (chmod 600!) z listą `{content, domain, source,
   technologies, repos, mcp_servers}` → `python3 scripts/rag.py stage /tmp/kandylX.json`
   → zbierz `candidate_id` → **shred pliku**. Maksymalnie 10 na przegląd (limit policyjny
   jest też w skrypcie).
7. **Show** — wypisz użytkownikowi tabelkę: id / domena / fragment treści / breadcrumbи.
8. **Decide WYŁĄCZNIE na jawne orzeczenie użytkownika**:
   `python3 scripts/rag.py decide <id> approve|reject ["nota"]`. Nigdy z własnej inicjatywy,
   nigdy automatycznie.

## Kanał i bezpieczeństwo
- Skrypty gadają z `local-rag` PRZEZ proxy mcpproxy: `https://mcpproxy.rmikl.pl/mcp/p/rag`
  (`$RAG_MCP_URL` nadpisuje default), Bearer token z `$MCP_TOKEN_FILE` (domyślnie token klastera;
  czytywany ciszo, nigdy nie drukowany ani logowany).
- Odczyt idzie przez wrapper `call_tool_read`, zapis przez `call_tool_write`
  (zatwierdzone testem 2026-12-06; write nie wymaga elicitation, destructive tak).
- Zero sekretów w treściach kandydatów — scrubbing w `fetch_transcript.py` to tylko
  pierwsza linia obrony; Ty sprawdzasz przed stagediem.

## Fail mode'y (zgłaszaj, nie obechodź)
- `APPROVAL_UNAVAILABLE` → narzędzie sklasyfikowane jako destructive; stop + raport.
- HTTP 401/403 z proxy → token/przypisanie profilu; zgłoś operatorowi.
- Brak sesji o podanym id → sprawdź listę przez skill `rag-sessions`.
- Pusty/halucynujący transkrypt → sesja może być jeszcze w WAL; odczekaj lub użyj
  `opencode api get /api/session/<id>/message` jako źródła alternatywnego.
