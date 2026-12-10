# AI Review & Verification Notes

Log of tasks where AI assistance or reference configs were reviewed, tested, corrected, and verified against actual tool/query output.

*(Only record real issues encountered and how you verified the fix.)*

## Entry Template

### [Date / Phase] Short Task Title
- **Task:** What was being built or configured
- **Initial / AI Output:** What was suggested or generated
- **What Was Wrong or Changed:** Bug, edge case, or assumption caught during review/testing
- **Verification:** Exact query, test, or command run to prove the fix works

---

## Entries

### Pre-Flight Review (Setup)
- **Task:** Connecting `search-api` / host scripts and Docker Compose services to `elastic/start-local`
- **Initial Output / Doc Assumption:** Guide expected `NETWORK` inside `elastic-start-local/.env` and a single `ES_HOST=http://es-local-dev:9200`
- **What Was Wrong or Changed:** Inspected `start-local.sh` and generated `.env` keys; `elastic-start-local/.env` omits `NETWORK` (`docker network ls` shows `elastic-start-local_default`), and `es-local-dev` only resolves inside Docker—host scripts (`uvicorn`, `load.py`, `eval_search.py`, `pytest`) must target `http://localhost:9200`.
- **Verification:** Verified `docker network ls` (`elastic-start-local_default`) and Python `Elasticsearch('http://localhost:9200', ...).info()` returning `docker-cluster 9.6.0`.
