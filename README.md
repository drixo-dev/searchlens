# SearchLens

Multi-tenant B2B content search service and Elastic Stack observability pipeline (`Filebeat -> Logstash -> Elasticsearch -> Kibana`), built over a synthetic 50,000-document corpus across 12 customer tenants (`t01`–`t12`).

## Architecture

```text
Locust ──► search-api (FastAPI) ──► Elasticsearch
              │  X-Tenant-ID filter     ├─ content_live (alias) → content_v1 / content_v2
              │  typo + synonyms        └─ content_naive (dynamic baseline)
              │  facets, PIT + search_after
              ▼ JSON logs (./logs/search-api.log)
           Filebeat ──► Logstash ──► Elasticsearch data stream (logs-searchlens-dev + ILM)
                                          │
                                          ▼
                                       Kibana (Lens dashboards, ES|QL, Alerting)
```

## Project Layout

```text
searchlens/
├── elastic-start-local/   # Local Elasticsearch & Kibana 9.6.0 (git-ignored)
├── .env.example           # Environment template (copy to .env)
├── api/                   # FastAPI service (to be built in Phase 3)
├── data/                  # Corpus generator & bulk loader (Phase 2)
├── elastic/               # Mappings, ILM policy, log index template (Phases 2 & 5)
├── filebeat/              # Filebeat input & Logstash output config (Phase 5)
├── logstash/pipeline/     # Logstash filter & data stream output (Phase 5)
├── load/                  # Locust load & spike test suite (Phase 7)
├── eval/                  # Relevance evaluation harness (Phase 7)
├── tests/                 # Pytest integration & isolation suite (Phase 8)
├── docs/                  # Setup logs, AI review notes, screenshots
├── logs/                  # Shared JSON log directory (git-ignored)
└── results/               # Locust CSV outputs (git-ignored)
```

## Quick Start (Local Stack)

1. Copy `.env.example` to `.env` and set `ES_PASSWORD` from `elastic-start-local/.env`.
2. Start Elasticsearch & Kibana:
   ```fish
   cd elastic-start-local
   ./start.sh
   ```
3. Activate Python environment:
   ```fish
   source .venv/bin/activate.fish
   ```

## Progress & Notes

- Setup details & environment checks: [`docs/setup-log.md`](docs/setup-log.md)
- AI review/verification log: [`docs/ai-notes.md`](docs/ai-notes.md)

## Measured Results *(fill after running Phases 2, 4, and 7)*

- **Bulk indexing throughput:** `content_v1` — **50,000 docs in 3.58s (13,953 docs/sec)**; `content_naive` — **50,000 docs in 2.02s (24,735 docs/sec)** (`chunk_size=2000`, measured end-to-end through `_refresh`).
- **Relevance evaluation (`naive` vs `tuned`, synthetic 50K corpus):** `_pending_`
- **Locust load test (steady & spike):** `_pending_`
- **Limits:** Corpus and ground-truth topic labels are synthetic, designed to isolate analyzer, synonym, typo, and tenant-filter behavior.
