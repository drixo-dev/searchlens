# SearchLens — Big-Picture Roadmap (What We Are Building & Why)

## The Real-World Problem
Imagine a B2B sales-training app (like Mindtickle) used by **12 different companies (`t01`–`t12`)**.
Each company stores thousands of training docs (courses, playbooks, quizzes).

A user opens the search bar and expects 4 things SQL `LIKE '%...%'` cannot do well:
1. **Synonyms:** Searching `"rebuttal"` should still find a course titled `"Objection Handling Guide"`.
2. **Typo Tolerance:** Searching `"objectoin"` should still match `"Objection"`.
3. **Autocomplete + Private Filters:** Typing `"obj hand"` shows dropdown suggestions; filtering by `Type = playbook` shows **only** Company `t03`'s playbooks (never Company `t05`'s!) and shows counts per category.
4. **Monitoring (Observability):** If search gets slow or throws errors, engineers need dashboards (`p95 latency`, `error rate`, `zero-result searches`) and alerts.

---

## Full System Diagram & Every Tool's Role

```text
[1. Users / Locust] ──HTTP──► [2. search-api (FastAPI)] ──queries──► [3. Elasticsearch (Search)]
                                        │                                  ├─ content_live (tuned)
                                        │ writes 1 JSON line/req           └─ content_naive (dumb)
                                        ▼
                             ./logs/search-api.log
                                        │
                                        ▼
[4. Filebeat] ──ships──► [5. Logstash] ──writes──► [6. Elasticsearch (Logs)] ──► [7. Kibana]
(Reads file safely)      (Cleans/masks)           (Data stream + 7d ILM)         (Charts + Alerts)
```

### Pipeline A — Serving Searches
1. **Users / `Locust` (Traffic Simulator):** Pretends to be 50–200 concurrent users typing searches, typos, and autocomplete prefixes.
2. **`search-api` (FastAPI Python Backend):** Sits between users and Elasticsearch for security & control. Checks `X-Tenant-ID`, builds safe queries, returns JSON results, and writes 1 JSON log line per request to `./logs/search-api.log`.
3. **Elasticsearch (Search Indices):** Stores the 50,000 courses in two copies:
   - `content_naive`: Default dynamic mapping (our "before" baseline).
   - `content_live`: Alias (nickname/pointer) pointing to `content_v1` (or `content_v2` later) with explicit types, search-time synonyms, and autocomplete.

### Pipeline B — The ELK / Elastic Observability Stack
*Why ELK instead of reading `.log` files?* On multi-server production systems handling thousands of requests/sec, you cannot SSH into every machine to `grep` text files.

4. **Filebeat (The Lightweight Courier):** Tiny agent sitting beside `search-api`. Watches `./logs/search-api.log` and forwards new lines to Logstash. Keeps a **registry** (bookmark of shipped byte offsets) so restarts never lose or duplicate logs.
5. **Logstash (The Sorting & Cleaning Factory):** `input → filter → output` processor. Parses `ts` into `@timestamp`, masks email addresses (`[email]`), adds `outcome` (`ok` / `client_error` / `error`), and writes to Elasticsearch.
6. **Elasticsearch (Log Storage + Data Stream + ILM):** Stores cleaned logs in `logs-searchlens-dev` (append-only time-series **Data Stream**). **ILM (Index Lifecycle Management)** rotates indices daily/at 1 GB and auto-deletes logs after 7 days.
7. **Kibana (The Control Room UI):** `http://localhost:5601` — **Discover** (trace raw logs by `request_id`), **Lens Dashboards** (`p95`, error %, zero-result queries), **ES|QL** (pipe queries), and **Alerts** (notify on 5xx spikes).

### Offline Checker
8. **`eval/eval_search.py`:** Fires ~45 labeled test queries (exact, typo, synonym) at `content_naive` vs `content_live` to measure `Precision@10` and zero-result rate.

---

## How Synonyms Work Simply (`"rebuttal"` → `"objection handling"`)
- Think of it like **Ctrl+F with a manual dictionary**: `"objection handling, rebuttal"`.
- No ML or complex graph algorithm needed for interviews: `synonym_graph` expands `"rebuttal"` at search time into `("rebuttal" OR ("objection" followed immediately by "handling"))`, preserving word order for multi-word phrases.

---

## Build Phases & Status
1. **Phase 1 (Done):** Inverted index, `_` commands, primary/replica shards, BM25 math, dynamic mapping risks.
2. **Phase 2 (In Progress):** `mapping_v1.json` + `mapping_naive.json` (**done**); `gen_corpus.py` + `load.py` (**next**).
3. **Phase 3:** `search-api` FastAPI endpoints + `PIT`/`search_after` + JSON request logging.
4. **Phase 4:** Zero-downtime `content_v1` → `content_v2` `_reindex` + atomic alias swap.
5. **Phase 5:** `ilm.json`, `logs_template.json`, `filebeat.yml`, `search.conf`, `docker-compose.yml` + durability test.
6. **Phase 6:** Kibana Data View, Discover trace, Lens dashboard, ES|QL queries, chaos alert.
7. **Phase 7:** `eval_search.py` + Locust steady & spike benchmarks.
8. **Phase 8:** 8 `pytest` integration & tenant-isolation tests + clean cold-start verify.
9. **Phase 9:** Final `README.md`, screenshots, `docs/ai-notes.md`, resume update + PDF compile, demo rehearsal.
