"""Bulk loader for SearchLens: creates indices from JSON mappings and streams 50K docs.

Chunk 3A: ES connection helper, index recreation, and bulk-action formatter.
Chunk 3B will run the timed bulk load, restore refresh_interval, and attach content_live alias.
"""

import json
import os
import time
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from elasticsearch import Elasticsearch, helpers

from data.gen_corpus import generate_corpus

ROOT = Path(__file__).resolve().parent.parent


def connect_es() -> Elasticsearch:
    """Connect from the host machine using .env credentials."""
    load_dotenv(ROOT / ".env")
    # Host scripts talk to localhost:9200 (es-local-dev only resolves inside Docker).
    es_url = os.getenv("ES_URL", "http://localhost:9200")
    password = os.environ["ES_PASSWORD"]
    return Elasticsearch(es_url, basic_auth=("elastic", password))


def recreate_index(es: Elasticsearch, index_name: str, mapping_file: Path) -> None:
    """Delete an index if present, then create it fresh from its JSON schema."""
    if es.indices.exists(index=index_name):
        es.indices.delete(index=index_name)
    with mapping_file.open() as f:
        cfg = json.load(f)
    es.indices.create(
        index=index_name,
        settings=cfg.get("settings"),
        mappings=cfg.get("mappings"),
    )


def bulk_actions(index_name: str, with_sayt: bool) -> Iterator[dict]:
    """Wrap each generated doc into Elasticsearch's _bulk action format."""
    for doc_id, doc in generate_corpus():
        source = dict(doc)
        if with_sayt:
            source["title_sayt"] = source["title"]
        yield {"_index": index_name, "_id": doc_id, "_source": source}


def load_index(
    es: Elasticsearch,
    index_name: str,
    mapping_file: Path,
    *,
    with_sayt: bool,
    restore_refresh: bool,
) -> tuple[int, float, float]:
    """Recreate an index, bulk-load 50K docs, make them searchable, and return stats."""
    recreate_index(es, index_name, mapping_file)
    start = time.perf_counter()
    success, errors = helpers.bulk(
        es.options(request_timeout=60),
        bulk_actions(index_name, with_sayt=with_sayt),
        chunk_size=2000,
    )
    if errors:
        raise RuntimeError(f"Bulk load errors on {index_name}: {errors[:3]}")
    if restore_refresh:
        es.indices.put_settings(index=index_name, settings={"index": {"refresh_interval": "1s"}})
    es.indices.refresh(index=index_name)
    elapsed = time.perf_counter() - start
    return success, elapsed, success / elapsed


def point_alias(es: Elasticsearch, alias_name: str, target_index: str) -> None:
    """Atomically point alias_name exclusively to target_index."""
    actions: list[dict] = []
    if es.indices.exists_alias(name=alias_name):
        existing = list(es.indices.get_alias(name=alias_name).keys())
        actions.extend({"remove": {"index": idx, "alias": alias_name}} for idx in existing)
    actions.append({"add": {"index": target_index, "alias": alias_name}})
    es.indices.update_aliases(actions=actions)


if __name__ == "__main__":
    client = connect_es()
    for name, m_file, sayt, restore in [
        ("content_v1", ROOT / "elastic" / "mapping_v1.json", True, True),
        ("content_naive", ROOT / "elastic" / "mapping_naive.json", False, False),
    ]:
        count, secs, rate = load_index(
            client, name, m_file, with_sayt=sayt, restore_refresh=restore
        )
        print(f"{name}: loaded {count} docs in {secs:.2f}s ({rate:,.0f} docs/sec)")

    point_alias(client, "content_live", "content_v1")
    print("Alias content_live -> content_v1 ready.")
