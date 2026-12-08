---
name: rag-sessions
description: Listuj sesje OpenCode dla konkretnego profilu/przestrzeni roboczej (np. robert). Używaj gdy rag-writer (lub użytkownik) chce zobaczyć jakie sesje istnieją, zanim przeładujesz je na wiedzę RAG.
---

# Listowanie sesji OpenCode po profilu

## Jak sesje mapują się na profil
OpenCode trzyma sesje w SQLite per instancja serwisu. Profil `robert` ma wygaszy
przez direnv `XDG_DATA_HOME`, więc jego baza żyje w
`~/robert/.data/opencode/opencode.db` (base/prosty profil: `~/.local/share/opencode/opencode.db`).
Skrypt znajduje bazę automatycznie: `--db` > `$OPENCODE_DB` > live serwis (pid z
`opencode api get /api/info` + `lsof`) > lista kandydatów per profil. Nie ma kolumny
„profil" — filtrujemy po **katalogu roboczym** sesji (`PROFILE_DIRS` w skrypcie:
`robert` → `/Users/rmikl/robert`). Dostęp wyłącznie do odczytu (`mode=ro`).

## Użycie
```sh
python3 scripts/list_sessions.py --profile robert --limit 20
python3 scripts/list_sessions.py --directory /Users/rmikl    # matching prefiksem
python3 scripts/list_sessions.py --profile robert --json     # maszynowo
python3 scripts/list_sessions.py --include-archived          # z archiwami
```
Flagi: `--limit N` (domyślnie 20), `--db ŚCIEŻKA` (nadpisuje DB / `$OPENCODE_DB`).

Alternatywa na żywo (API serwera, jeśli działa): `opencode api get /api/session`.

## Co zwraca skrypt
Kolumny: `id | tytuł | agent/model | ostatnia modyfikacja | liczba wiadomości`.
Pełne id (`ses_…`) przekazujemy dalej — do skilla `rag-session-distill`,
który zamienia transkrypt sesji w kandydatów wiedzy RAG.
