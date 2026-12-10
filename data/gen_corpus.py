"""Synthetic multi-tenant sales-enablement corpus generator for SearchLens.

Chunk 2A: Fixed domain data (skewed tenant distribution + 12 ground-truth topics).
Chunk 2B will add the document builder and generator function.
"""

# Uneven tenant sizes totaling 50,000 docs (simulates B2B SaaS tenant skew).
# Note: t01 exceeds 10,000 docs so Phase 3 can prove PIT + search_after past ES's 10k window.
TENANT_COUNTS: dict[str, int] = {
    "t01": 15000,
    "t02": 9000,
    "t03": 6000,
    "t04": 5000,
    "t05": 4000,
    "t06": 3000,
    "t07": 2500,
    "t08": 2000,
    "t09": 1500,
    "t10": 1000,
    "t11": 600,
    "t12": 400,
}

# Each topic maps an internal ground-truth ID -> canonical phrase (always stored in docs)
# and a synonym phrase (never stored in docs, used to test search-time synonyms).
# "icp_targeting" ("ICP" / "ideal customer profile") is intentionally left out of mapping_v1
# so Phase 4 can demonstrate zero-downtime _reindex + alias cutover to mapping_v2.
TOPICS: list[dict[str, str]] = [
    {"id": "objection_handling", "canonical": "objection handling", "synonym": "rebuttal"},
    {"id": "onboarding", "canonical": "onboarding", "synonym": "ramp-up"},
    {"id": "discovery_calls", "canonical": "discovery calls", "synonym": "qualification calls"},
    {"id": "quota_planning", "canonical": "quota", "synonym": "target"},
    {"id": "cold_outreach", "canonical": "cold outreach", "synonym": "prospecting"},
    {"id": "negotiation", "canonical": "negotiation", "synonym": "deal terms"},
    {"id": "product_demo", "canonical": "product demo", "synonym": "walkthrough"},
    {"id": "pipeline_review", "canonical": "pipeline review", "synonym": "funnel check"},
    {"id": "deal_closing", "canonical": "deal closing", "synonym": "win strategy"},
    {"id": "account_expansion", "canonical": "account expansion", "synonym": "upsell"},
    {"id": "forecasting", "canonical": "revenue forecasting", "synonym": "sales projection"},
    {"id": "icp_targeting", "canonical": "ICP", "synonym": "ideal customer profile"},
]

CONTENT_TYPES = ["course", "module", "quiz", "playbook", "battlecard"]
DIFFICULTIES = ["beginner", "intermediate", "advanced"]
ACTIONS = ["Mastering", "Scaling", "Accelerating", "Practical", "Advanced", "Playbook for", "Field Guide to", "Bootcamp on"]
PERSONAS = ["SDRs", "Account Executives", "Sales Managers", "Solutions Engineers", "Customer Success", "Enterprise Reps"]
INDUSTRIES = ["SaaS", "FinTech", "Healthcare", "DevTools", "Cybersecurity", "E-Commerce", "Cloud Infra"]
TAG_POOL = ["b2b", "enterprise", "smb", "outbound", "inbound", "ai-sales", "renewal", "pricing", "enablement", "coaching"]


import json
import random
from datetime import datetime, timedelta, timezone
from typing import Iterator


def build_doc(tenant_id: str, seq: int, rng: random.Random, base_time: datetime) -> tuple[str, dict]:
    """Create one deterministic synthetic content document (id, payload)."""
    topic = rng.choice(TOPICS)
    content_type = rng.choice(CONTENT_TYPES)
    action = rng.choice(ACTIONS)
    persona = rng.choice(PERSONAS)
    industry = rng.choice(INDUSTRIES)

    title = f"{action} {topic['canonical']} for {persona} in {industry} (Unit {seq})"
    body = (
        f"This {content_type} teaches {persona} practical {topic['canonical']} workflows in {industry}. "
        f"Teams practice {topic['canonical']} scenarios and apply structured coaching checklists."
    )
    created_at = (base_time - timedelta(days=rng.randint(0, 180))).strftime("%Y-%m-%dT%H:%M:%SZ")

    doc_id = f"{tenant_id}-{seq:06d}"
    doc = {
        "tenant_id": tenant_id,
        "title": title,
        "body": body,
        "content_type": content_type,
        "topic": topic["id"],
        "tags": rng.sample(TAG_POOL, k=rng.randint(2, 3)),
        "difficulty": rng.choice(DIFFICULTIES),
        "duration_min": rng.randint(5, 90),
        "rating": round(rng.uniform(3.2, 5.0), 1),
        "created_at": created_at,
    }
    return doc_id, doc


def generate_corpus(seed: int = 42) -> Iterator[tuple[str, dict]]:
    """Stream (doc_id, doc) pairs across all tenants without holding 50K dicts in RAM."""
    rng = random.Random(seed)
    base_time = datetime(2026, 12, 10, 0, 0, 0, tzinfo=timezone.utc)
    for tenant_id, count in TENANT_COUNTS.items():
        for seq in range(1, count + 1):
            yield build_doc(tenant_id, seq, rng, base_time)


if __name__ == "__main__":
    samples = []
    total = 0
    for doc_id, doc in generate_corpus():
        total += 1
        if len(samples) < 2:
            samples.append({"_id": doc_id, **doc})
    print(f"Total documents generated: {total}")
    print(json.dumps(samples, indent=2))

