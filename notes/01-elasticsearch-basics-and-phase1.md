# Phase 1 Notes — Elasticsearch Core Concepts, Shards, BM25 & Line-by-Line Outputs

> Point-wise revision notes covering **What**, **Why**, **How**, **Examples**, and **every field in the JSON outputs**.

---

## 1. Core Building Blocks (What Everything Actually Is)

- **Relational DB (MySQL / PostgreSQL) vs Elasticsearch:**
  - **SQL DB:** Great for exact rows, joins, and transactions (`WHERE id = 5`). Slow when searching messy text with typos, ranking by relevance, and counting facets at once.
  - **Elasticsearch:** A distributed search & analytics engine built on **Apache Lucene**. Stores **JSON documents** and builds an **inverted index** (`word → [doc_ids]`, like a book's index at the back) so queries jump straight to matching IDs instead of scanning every row.
- **Hierarchy:**
  - **Document:** One JSON record (like a table row). Example: `{"title": "Handling pricing objections", "tenant": "a"}`.
  - **Index:** A collection of similar documents (like a SQL table, e.g., `demo`).
  - **Node:** One running Elasticsearch server (`es-local-dev`).
  - **Cluster:** One or more nodes working together (`docker-cluster`).
- **Shards (Primary vs Replica) — Crucial Concept:**
  - **What is a shard?** Imagine splitting a 1,000-page encyclopedia into 5 books of 200 pages so 5 people can search in parallel. A **shard** is one slice of an index (a full Lucene search engine under the hood).
  - **Primary Shard:** The original/main copy of a slice. Every write (create/update/delete) goes to the primary shard first.
  - **Replica Shard:** An exact backup copy of a primary shard.
  - **Why replicas exist:**
    1. **Failover (High Availability):** If Node 1 crashes, Node 2's replica gets promoted to primary—no data loss.
    2. **Read Speed:** Search queries can hit *either* the primary or a replica, spreading read traffic.
  - **Golden Rule:** Elasticsearch **never** places a replica on the same node as its primary (if that 1 machine dies, both copies would die anyway!).
  - **Cluster Health Colors:**
    - **Green:** All primary + replica shards assigned.
    - **Yellow:** All **primary** shards work (reads/writes succeed), but at least one **replica** has no separate node to live on (normal on a 1-node local setup if `replicas >= 1`).
    - **Red:** At least one **primary** shard is missing (some data is unavailable).
- **Kibana:** Web UI for Elasticsearch. **Dev Tools (`</>`)** sends HTTP + JSON requests directly to `localhost:9200`.

---

## 2. How Commands Are Written & What `_` Means

- **Request format:**
  ```text
  <HTTP_METHOD> <index_name>/_<builtin_action>?<query_params>
  { <JSON request body> }
  ```
  - `POST _analyze` → cluster/stateless command (no index needed).
  - `PUT demo/_doc/1?refresh=wait_for` → save doc with ID `1` into index `demo`.
  - `GET demo/_search` → search inside `demo`.
  - `GET demo/_mapping` → inspect schema of `demo`.
  - `DELETE demo` → delete index `demo`.
- **Why `_` (underscore) is everywhere:**
  - Leading `_` marks **Elasticsearch built-in endpoints and system metadata** so they never clash with *your* index names or *your* JSON fields.
  - **Built-in endpoints:** `_analyze`, `_doc`, `_search`, `_mapping`, `_bulk`, `_reindex`, `_aliases`, `_pit`.
  - **System metadata in responses:** `_index`, `_id`, `_version`, `_score`, `_source` (your stored JSON), `_shards`, `_seq_no`, `_primary_term`.
  - Example: In `GET demo/_mapping`, `demo` is *your* index; `_mapping` is Elastic's built-in command. In a search hit, `title` is *your* field; `_score` is Elastic's metadata.

---

## 3. Phase 1 Steps & Line-by-Line Output Breakdown

### Step 1 — Test the Analyzer (`POST _analyze`)
```json
POST _analyze
{ "analyzer": "standard", "text": "Handling Pricing Objections" }
```
- **What:** Dry-run text processor (saves nothing to disk).
- **Why:** If a document says `"Pricing"` and a user searches `"pricing"`, exact string matching would miss. Running the same analyzer at **index time** and **search time** ensures both become lowercase tokens.
- **How `standard` analyzer works:**
  1. **Tokenizer** splits on whitespace/punctuation → `"Handling"`, `"Pricing"`, `"Objections"`.
  2. **Lowercase filter** lowercases each token.
- **Output line-by-line:**
  ```json
  { "token": "handling", "start_offset": 0, "end_offset": 8, "type": "<ALPHANUM>", "position": 0 }
  ```
  - `token`: Exact word saved in the inverted index (`"handling"`, `"pricing"`, `"objections"`).
  - `start_offset` / `end_offset`: Character positions in the original string (`"Handling..."[0:8]` = `"Handling"`). Used by UIs to **highlight** matching words in bold.
  - `type`: Token category (`<ALPHANUM>` = letters/numbers, vs `<NUM>` etc.).
  - `position`: Word order (`0`, `1`, `2`). Needed for **phrase searches** (`"pricing objections"` verifies position `1` is followed immediately by `2`).

---

### Step 2 — Save Two Documents (`PUT demo/_doc/1?refresh=wait_for`)
```json
PUT demo/_doc/1?refresh=wait_for
{ "title": "Handling pricing objections", "tenant": "a" }
```
- **What:** Creates (or overwrites) a document at ID `1` in index `demo`. (Using `POST demo/_doc` without an ID lets Elastic auto-generate a random ID.)
- **Why `?refresh=wait_for` (and what Near-Real-Time means):**
  - **How a write works internally:**
    1. Elastic writes the doc to an **in-memory buffer** + appends it to a disk write-ahead log (**translog**) so a power cut won't lose it. At this instant, it is **not searchable yet**.
    2. Every **1 second** (`refresh_interval`), a background **refresh** turns the memory buffer into a searchable **Lucene segment** on disk.
    3. That ~1-second lag is why Elasticsearch is called **Near-Real-Time (NRT)**.
  - `?refresh=wait_for` tells Elastic: *"Hold the HTTP response until the next refresh makes this doc searchable."*
- **Output line-by-line:**
  - `"_index": "demo"` → Index name.
  - `"_id": "1"` → Document ID.
  - `"_version": 1` → Increments (`1 → 2 → 3`) every time you re-`PUT` ID `1`.
  - `"result": "created"` → `"created"` on first write; `"updated"` if overwriting an existing ID.
  - `"_shards": { "total": 2, "successful": 1, "failed": 0 }`:
    - **Why `total: 2` and `successful: 1`?** Default new indices have **1 primary shard + 1 replica shard = 2 total shard copies**. On our 1-node setup, the **primary succeeded (`1`)**, while the replica stays unassigned (not failed) because Elastic won't place a replica on the same node as its primary.
  - `"_seq_no": 0` (doc 1), `"_seq_no": 1` (doc 2): Monotonic write counter per shard (`0, 1, 2...`).
  - `"_primary_term": 1`: Increments only if the primary node dies and a new primary is elected.
  - **Why `_seq_no` + `_primary_term` exist (Concurrency Safety):** If two workers read doc 1 at `_seq_no=0` and both try to update it (`?if_seq_no=0&if_primary_term=1`), the first succeeds (`_seq_no` becomes `1`), and the second gets `409 Conflict` instead of silently overwriting Worker 1's update.

---

### Step 3 — Search & BM25 Scoring (`GET demo/_search` with `"explain": true`)
```json
GET demo/_search
{ "query": { "match": { "title": "pricing" } }, "explain": true }
```
- **What:** Runs a full-text search on `title` and outputs the math behind each `_score`.
- **Why:** Lets you debug *why* Doc A outranked Doc B instead of guessing.
- **How:** Elastic analyzes `"pricing"` → token `"pricing"`, looks up `"pricing"` in the inverted index (`→ [doc 1, doc 2]`), and scores both using **BM25**.
- **Top-level output line-by-line:**
  - `"took": 1` → Milliseconds spent inside Elasticsearch (excludes network latency).
  - `"timed_out": false` → Did not hit a query timeout.
  - `"_shards": { "total": 1, "successful": 1, "skipped": 0, "failed": 0 }`:
    - **Why `total: 1` here (vs `2` on `PUT`)?** A write must update **both** primary + replica (`2`). A read only needs **1 copy** of each shard (either primary OR replica = `1`).
  - `"hits.total": { "value": 2, "relation": "eq" }`:
    - `"eq"` = exact count. Above **10,000** matches, Elastic switches to `"relation": "gte"` (`10000+`) by default to avoid counting millions of hits (pass `"track_total_hits": true` if exact count is required).
  - `"max_score": 0.20309238` → Top score in `hits.hits`.
  - Per hit: `"_shard": "[demo][0]"` (index `demo`, shard `0`), `"_node"` (node ID), `"_id"`, `"_score"`, `"_source"` (your original JSON).

#### Deep Dive: What IS BM25 and How Does It Work?
- **What it is:** **BM25 (Best Matching 25)** is Elasticsearch's default ranking formula.
- **What problem it solves:** Simply counting word matches breaks in 3 ways:
  1. Common words (`"the"`, `"for"`) would outweigh rare meaningful words (`"objection"`).
  2. Repeating `"pricing"` 50 times in a spam doc would score 50× higher than mentioning it twice.
  3. A 10,000-word article mentioning `"pricing"` once would tie with a 3-word title `"Handling pricing objections"`.
- **How BM25 fixes all 3 (`score = boost * idf * tf`):**
  1. **`boost` (`2.2`):** Internal scale factor (`k1 + 1 = 1.2 + 1 = 2.2`), multiplied by any custom field boost (e.g., `title^3`).
  2. **`idf` (Inverse Document Frequency — Rarity):**
     $$\text{idf} = \ln\left(1 + \frac{N - n + 0.5}{n + 0.5}\right)$$
     - `N` = total docs with this field (`2`); `n` = docs containing `"pricing"` (`2`).
     - Rare words (small `n`) get high IDF; words in every doc (like `"pricing"` here) get low IDF (`0.18232156` for **both** docs).
  3. **`tf` (Term Frequency Saturation + Length Normalization):**
     $$\text{tf} = \frac{\text{freq}}{\text{freq} + k_1 \cdot \left(1 - b + b \cdot \frac{dl}{avgdl}\right)}$$
     - `freq` (`1`): times `"pricing"` appears in *this* doc.
     - `k1` (`1.2`): **Saturation parameter** — going from 1 → 2 matches helps a lot; going from 20 → 21 barely adds score (defeats keyword stuffing).
     - `dl` (this doc's word count) vs `avgdl` (average word count across all docs = `(3 + 5)/2 = 4`):
       - **Doc 1** (`"Handling pricing objections"`): `dl = 3 < avgdl = 4` → `tf = 0.5063` → **`_score = 0.2031` (Winner)**
       - **Doc 2** (`"Pricing strategy for enterprise deals"`): `dl = 5 > avgdl = 4` → `tf = 0.4124` → **`_score = 0.1654`**
     - `b` (`0.75`): **Length penalty knob** (`0` = ignore length, `1` = full penalty, `0.75` = default).

---

### Step 4 — Inspect Guessed Schema (`GET demo/_mapping`)
- **What:** Returns the field schema Elasticsearch generated when you indexed doc 1.
- **Output line-by-line:**
  - `"type": "text"` → Analyzed/tokenized into the inverted index (supports full-text search; cannot sort or `GROUP BY` efficiently).
  - `"fields": { "keyword": { "type": "keyword", "ignore_above": 256 } }`:
    - **Multi-field:** Stores the exact unsplit string in a `.keyword` sub-field for exact filters (`tenant.keyword = "a"`), sorting, and aggregations.
    - `ignore_above: 256`: Strings longer than **256 characters** are **not** indexed in `.keyword` (prevents Lucene's 32KB single-term byte limit error and saves RAM).
- **Why dynamic mapping is risky in production:**
  1. `tenant` (`"a"`) doesn't need full-text search—building a `text` inverted index wastes RAM and disk.
  2. First doc permanently locks numeric/date types (`"price": 100` → `long`; later `100.5` or `"100"` causes errors or wrong truncation).
  3. Arbitrary JSON keys from user data can trigger **mapping explosion** (thousands of fields slowing down cluster metadata).

---

### Step 5 — Delete Index (`DELETE demo`)
- `"acknowledged": true` → Cluster metadata updated and all `demo` index files/shards deleted.

---

## 4. Interview Cheat Sheet (Phase 1)
1. **Why did `PUT` report `_shards.total: 2, successful: 1` while `_search` reported `total: 1`?**
   Writes replicate to primary + replica (2 copies total; replica stays unassigned on 1 node → `yellow`). Reads only need 1 healthy copy (primary OR replica).
2. **Why is Elasticsearch Near-Real-Time?**
   Writes hit memory buffer + translog immediately, but only become searchable after the background `1s` segment refresh.
3. **Explain BM25 in 15 seconds:**
   Ranks matches using word rarity (`IDF`), capped term-frequency returns (`k1`), and field-length normalization (`b`, `dl/avgdl`) so shorter, focused fields with rare matching terms win.
4. **Why explicit mappings instead of dynamic?**
   Avoids wasting `text` analysis on IDs (`keyword`), prevents first-doc type lock-in bugs, and prevents mapping explosions.
5. **What is `_seq_no` / `_primary_term` for?**
   Optimistic concurrency control—prevents stale concurrent writes from silently overwriting newer updates.
