# Phase 2 Notes — Mappings, Custom Analyzers & Bulk Indexing

> Point-wise notes covering **What**, **Why**, **How**, and **concrete examples** for every concept.

---

## Chunk 1 — Explicit Index Mapping & Analyzers (`elastic/mapping_v1.json`)

### 1. Settings (`number_of_shards`, `replicas`, `refresh_interval`)
- **`number_of_shards: 1`**
  - **What:** Splits the index into 1 Lucene shard.
  - **Example:** 50,000 short docs (~15–30 MB) fit easily in 1 shard. Using 5 shards on a 1-node laptop adds 5× coordination overhead for zero gain.
- **`number_of_replicas: 0`**
  - **What:** Zero backup copies while running locally on 1 node.
  - **Example:** On 1 node, `replicas: 1` leaves `content_v1` in **yellow** health forever (cannot put replica on same node). `replicas: 0` turns `content_v1` **green**. (In multi-node prod, set `replicas: 1`+.)
- **`refresh_interval: "-1"` (Temporary for bulk load)**
  - **What:** Pauses the automatic `1s` memory-buffer → searchable-segment refresh.
  - **Example:** Loading 50,000 docs over 15 seconds with `1s` refresh builds ~15 tiny segments and triggers constant background merges. Turning it off (`"-1"`) lets Elastic stream large batches straight in; afterwards we restore `"1s"` and run `POST content_v1/_refresh`.

---

### 2. Custom Analyzers (`content_index` vs `content_search`)
- **`asciifolding` token filter:**
  - **What:** Converts accented Unicode letters to plain ASCII.
  - **Example:** `"Sales Résumé"` → `"sales"`, `"resume"` — so searching `"resume"` still matches `"Résumé"`.
- **`synonym_graph` token filter:**
  - **What:** Expands words/multi-word phrases into equivalent search terms while preserving word positions.
  - **Example:** Rule `"objection handling, rebuttal"`. Searching `"rebuttal"` builds a graph query matching **either** `"rebuttal"` **or** the exact sequence `"objection"` (pos 0) → `"handling"` (pos 1). Legacy `synonym` flattens positions and breaks multi-word phrases; `synonym_graph` handles multi-word phrases properly.
- **Why split `analyzer` (`content_index`) vs `search_analyzer` (`content_search`)?**
  - **Index-time synonyms (bad here):** Every `"objection handling"` doc also stores `"rebuttal"` on disk (larger index), and adding a new synonym tomorrow forces re-indexing all 50,000 docs.
  - **Search-time synonyms (what we use):** Index stores clean original text (`lowercase` + `asciifolding` only). Synonyms expand only at query time (`search_analyzer`).

---

### 3. Explicit Field Types (`mappings.properties`)
- **`keyword` (`tenant_id`, `content_type`, `topic`, `tags`, `difficulty`):**
  - **What:** Stored verbatim without splitting into words.
  - **Example:** `"discovery_call"` or `["enterprise", "b2b"]` stays exact for filtering (`tenant_id = "t03"`) and aggregations (facet counts).
  - **Array note:** Elasticsearch supports JSON arrays natively on *any* field type—`"tags": ["pricing", "saas"]` works directly with `"type": "keyword"`.
- **`text` (`title`, `body`):**
  - **What:** Analyzed with `content_index` on write and `content_search` on query for full-text BM25 search.
- **`search_as_you_type` (`title_sayt`):**
  - **What:** Specialized type for prefix autocomplete (typing `"obj hand"` before pressing Enter).
  - **Example:** Standard `text` indexes `"objection"` (so `"obj"` wouldn't match). `search_as_you_type` automatically builds subfields (`title_sayt._2gram`, `title_sayt._3gram`) storing prefix shingles so `"obj hand"` matches `"Objection Handling..."`. Kept separate from `title` so prefix subfields don't skew normal search BM25 scores.
- **Numeric & Date (`duration_min: integer`, `rating: float`, `created_at: date`):**
  - **What:** Enables range filters (`duration_min <= 20`, `rating >= 4.5`, `created_at >= "2026-01-01"`).

---

### 4. JSON File vs Dev Tools Syntax
- Dev Tools uses `PUT content_v1\n{ ... }` (HTTP method + URL + JSON body).
- `elastic/mapping_v1.json` is pure JSON (`{ "settings": ..., "mappings": ... }`) so Python's `json.load()` can pass it directly to `es.indices.create(index="content_v1", body=...)`.

---

### 5. Explaining Your Dev Tools Output (Chunk 1 Verification)
- **`PUT content_v1` output:**
  - `"acknowledged": true` → Elasticsearch cluster saved your index schema.
  - `"shards_acknowledged": true` → Storage shard (`[content_v1][0]`) was created and is ready for writes.
- **`POST content_v1/_analyze` with `content_index` on `"rebuttal"`:**
  - Returns **1 token** (`"rebuttal"`). Index stays clean and small with only original words.
- **`POST content_v1/_analyze` with `content_search` on `"rebuttal"`:**
  - Returns a **2-path token graph**:
    ```text
    Position 0         Position 1
    [ "objection" ] ──► [ "handling" ]   (type: SYNONYM)
    [          "rebuttal"            ]   (positionLength: 2, skips pos 0→2)
    ```
  - **What `positionLength: 2` means:** Because `"rebuttal"` (1 word) equals `"objection handling"` (2 words), Elastic marks `"rebuttal"` as spanning 2 positions so a search for `"rebuttal"` matches docs containing `"objection"` followed by `"handling"`.
- **`DELETE content_v1`:** `"acknowledged": true` — cleaned up the test index so `data/load.py` can build and time-load it in Chunk 3.

---

## Chunk 2A — Corpus Constants, Ground Truth & Tenant Skew (`data/gen_corpus.py`)

### 1. What Every Concept Means (Simple Analogies)
- **What is a Tenant (`t01`–`t12`)?**
  - Like **12 separate schools** sharing **1 library building** (Elasticsearch). Every book has a sticker (`tenant_id: "t03"`). When School `t03` searches, they must ONLY see `t03` books—never `t05`'s private books.
- **What is Tenant Skew (`t01 = 15,000` vs `t12 = 400`)?**
  - Real customers aren't equal size: `t01` is a huge company (30% of all docs); `t12` is a tiny startup (400 docs).
  - **Why `t01 > 10,000` matters:** Asking ES for *"results #10,001 to #10,010"* via normal page numbers (`from + size`) forces ES to sort 10,010 items first—so ES **blocks** it past 10,000. Having 15,000 docs in `t01` lets us prove **bookmark paging (`PIT + search_after`)** works past 10,000.
- **Plain-English Meaning of Sales Topics (just realistic domain words for Mindtickle):**
  - `objection handling` (*rebuttal*) = answering when a buyer says *"too expensive!"*
  - `onboarding` (*ramp-up*) = training a brand-new hire.
  - `discovery calls` (*qualification calls*) = first call to learn what the buyer needs.
  - `quota` (*target*) = monthly sales goal.
  - `cold outreach` (*prospecting*) = messaging someone who doesn't know you yet.
  - `negotiation` (*deal terms*) = discussing price/contract rules.
  - `product demo` (*walkthrough*) = showing the app live on screen.
  - `pipeline review` (*funnel check*) = checking all deals currently in progress.
  - `deal closing` (*win strategy*) = getting the buyer to sign and pay.
  - `account expansion` (*upsell*) = selling extra features to an existing customer.
  - `revenue forecasting` (*sales projection*) = predicting future revenue.
  - `ICP` (*ideal customer profile*) = description of the dream buyer *(reserved for Phase 4 upgrade)*.
- **Canonical vs Synonym + Ground Truth + `Precision@10`:**
  - Every generated doc writes **only** the `canonical` word (`"objection handling"`), **never** its `synonym` (`"rebuttal"`), and hides an answer-key field `"topic": "objection_handling"` (**ground truth**).
  - Later we search `"rebuttal"`: Dumb search (`content_naive`) finds **0**; Smart search (`content_live`) uses `synonym_graph` and finds matching docs.
  - **`Precision@10`** = out of the top 10 results returned, how many have the right `"topic"` answer key? (9 right out of 10 = `0.90`).
  - **Zero-result rate** = % of test searches that returned **0** docs.

---

## Chunk 2B — Document Builder & Streaming Generator (`data/gen_corpus.py`)

- **Why we needed this:** Chunk 2A only listed ingredient arrays (`TOPICS`, `ACTIONS`, `TENANT_COUNTS`); we had zero actual documents yet.
- **What `build_doc()` and `generate_corpus()` do:**
  1. **Deterministic Seed (`random.Random(42)`):**
     - *Normal:* Same seed = identical 50,000 docs every run, making benchmarks reproducible.
     - *10-year-old / library:* Like using the exact same shuffle pattern on a deck of cards so every replay deals the exact same books.
  2. **Deterministic ID (`doc_id = "t01-000001"`):**
     - *Normal:* Idempotent writes—re-running the loader overwrites `t01-000001` cleanly instead of inserting duplicates.
     - *Library:* Printing a unique barcode on every book cover so re-stocking updates that exact book instead of putting two copies on the shelf.
  3. **`yield` Generator (Streaming vs Giant List):**
     - *Normal:* `yield` produces 1 `(doc_id, doc)` pair at a time (`O(1)` memory) instead of allocating a 50,000-dict list in RAM.
     - *Library:* Instead of stacking all 50,000 books onto one desk until it collapses, you write 1 book, pass it to the loading cart, and reuse the desk.
  4. **Canonical Text Only:** `title` and `body` only contain `topic["canonical"]` (`"objection handling"`), while `"topic"` stores the ground-truth ID (`"objection_handling"`).

---

## Chunk 3A — Bulk Loader Setup & Action Format (`data/load.py`)

- **Why we needed this:** `gen_corpus.py` only builds docs in Python memory—nothing is stored inside Elasticsearch yet.
- **Why `localhost:9200` vs `es-local-dev:9200`:**
  - Inside Docker containers (Phase 5), services find ES by container name (`http://es-local-dev:9200`).
  - When running scripts on your host laptop (`load.py`, `eval_search.py`), `es-local-dev` doesn't exist in your laptop DNS—host scripts connect to `http://localhost:9200`.
- **Why `recreate_index()`:** Deletes old index (if any) and creates it fresh from JSON (`settings` + `mappings`) so re-runs stay repeatable and clean.
- **Why `_bulk` + `bulk_actions()` instead of 50,000 `PUT` calls:**
  - *Normal:* Sending 1 doc per HTTP call = 50,000 network round-trips (very slow). Bulk sends **2,000 docs per HTTP batch** (~25 trips total).
  - *Library / 10-year-old analogy:* Carrying 1 book at a time across town vs loading 2,000 books into a truck and making 25 trips.
- **Why `with_sayt=True` copies `title` → `title_sayt`:**
  - `content_v1` gets `title_sayt` so `search_as_you_type` powers autocomplete; `content_naive` skips it because it models dumping raw docs with zero schema tuning.

---

## Chunk 3B — Timed Bulk Load, Refresh Restore & Alias Pointer (`data/load.py`)

- **Why we needed this:** Chunk 3A only prepared helper functions; nothing had actually loaded data or created `content_live`.
- **What `load_index()` and `point_alias()` do:**
  1. **`helpers.bulk(es.options(request_timeout=60), ..., chunk_size=2000)`:**
     - Streams batches of 2,000 docs at a time (`options(request_timeout=60)` gives large batches plenty of HTTP timeout headroom).
  2. **Why toggle `refresh_interval` (`"-1"` → load → `"1s"` + `_refresh`):**
     - *Normal:* Leaving `1s` refresh on during bulk load forces Lucene to cut dozens of tiny disk segments and merge them mid-load. Disabling refresh during bulk load (and setting `replicas: 0`) maximizes throughput; restoring `"1s"` and calling `refresh()` makes all 50K docs immediately searchable.
     - *Library analogy:* Put a *"Closed while restocking"* sign on the library door, unload all 25 trucks at full speed, organize the shelves once (`refresh()`), then reopen the doors (`"1s"`).
  3. **Why we measure `elapsed` *after* `refresh()` completes:**
     - Docs aren't searchable until the refresh finishes, so timing through `refresh()` gives an honest, end-to-end `docs/sec` number.
  4. **What an Alias (`content_live → content_v1`) is:**
     - *Normal:* An index alias is a pointer/nickname. Code queries `content_live`, never `content_v1` directly—so in Phase 4 we can swap `content_live` from `content_v1` to `content_v2` atomically with zero downtime.
     - *10-year-old analogy:* Like a phone shortcut named **"Best Friend"** that points to a phone number—when your friend changes numbers (`v1 → v2`), you update the shortcut once and don't rewrite every caller's brain.
  5. **What `docs/sec` Means & Your Real Measured Numbers:**
     - **`docs/sec` = "Documents Per Second"** (how many JSON documents Elasticsearch can parse, analyze, and store every second).
     - *Library analogy:* Unloading 50,000 books onto library shelves in `3.58 seconds` = **`13,953` books per second (`docs/sec`)**.
     - **Why `content_v1` (`13,953 docs/sec`) took longer than `content_naive` (`24,735 docs/sec`):**
       - `content_v1` builds prefix autocomplete shingles (`._2gram`, `._3gram`) on `title_sayt` (`search_as_you_type`) for all 50,000 docs. That extra index-time work is why you only enable `search_as_you_type` on short titles, never on long `body` fields!
