# app/idea_generator.py
import os
from typing import Any, Dict, List, Optional
from datetime import datetime
from .config import settings
from openai import OpenAI  # requires openai>=1.40.0


def _short(s: Optional[str], n: int = 100) -> str:
    s = (s or "").strip()
    return (s[: n - 1] + "…") if len(s) > n else s


def propose_ideas_for_trend(
    trend: Dict[str, Any],
    context: Dict[str, Any],
    n_ideas: int = 10
) -> List[Dict[str, Any]]:
    """
    Return up to n_ideas context-aware ideas for a trend.
    Each idea has: id, title, kind ('copy' or 'video'), angle, cta, meta.
    """
    title = _short(trend.get("title"), 80)
    country = (trend.get("country") or trend.get("locale") or "").upper()
    rank = trend.get("rank")
    views = trend.get("views") or 0
    hashtags = trend.get("hashtags") or ""
    program = (context.get("program") or {}).get("name", "Rewards Program")
    cta_primary = (context.get("content") or {}).get("cta_primary", "View tasks")
    cta_secondary = (context.get("content") or {}).get("cta_secondary", "Program details")

    base = [
        # Copy concepts
        ("copy", f"{title} — {program} Spotlight",
         f"Tie the trend to vendor reward actions. Rank={rank or '—'}; Views≈{views:,}.", cta_primary),
        ("copy", f"{title} — Vendor Tips ({country or 'Global'})",
         "Give 3 practical steps to climb tiers this week.", cta_secondary),
        ("copy", f"{title} — Listing Quality Boost",
         "Focus on title, attributes, images. Show how this improves tier progress.", cta_primary),
        ("copy", f"{title} — Fast-Ship Challenge",
         "Nudge vendors to enable fast shipping / keep on-time shipping above target.", cta_primary),
        ("copy", f"{title} — Rating Lift Plan",
         "Teach responses & post-purchase care to keep 30-day rating ≥ 4.5.", cta_secondary),

        # Video concepts
        ("video", f"{title} — 30s Concept (Hook-Body-CTA)",
         f"Hook–Body–CTA short. Anchor to tier progress. Hashtags: {hashtags or '#rewards #vendors'}", cta_primary),
        ("video", f"{title} — Before/After (30s)",
         "Show ‘before’ listing vs ‘after’ optimized listing; end with tier badge motion.", cta_primary),
        ("video", f"{title} — 3 Tasks in 30s",
         "Flash the 3 most impactful weekly tasks to unlock a perk.", cta_primary),
        ("video", f"{title} — FAQ Snippets",
         "Answer 3 quick vendor questions about rewards eligibility & points.", cta_secondary),
        ("video", f"{title} — Proof of Progress",
         "Show progress bar rising as actions complete; end with CTA to open tasks.", cta_primary),
    ]

    ideas: List[Dict[str, Any]] = []
    for i, (kind, ttl, angle, cta) in enumerate(base, start=1):
        ideas.append({
            "id": f"idea_{rank or 0}_{i}",
            "title": ttl,
            "kind": kind,  # 'copy' or 'video'
            "angle": angle,
            "cta": cta,
            "meta": {"country": country, "hashtags": hashtags},
        })

    return ideas[: max(1, n_ideas)]


def _llm_client() -> OpenAI:
    key = settings.openai_api_key or os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is missing. Set it in environment or .env.")
    return OpenAI(api_key=key)


def generate_content_for_idea(idea: Dict[str, Any], trend: Dict[str, Any], context: Dict[str, Any]) -> str:
    """
    Expand an idea into markdown content using OpenAI, guided by the JSON context extractor.
    """
    client = _llm_client()
    model = settings.openai_model or "gpt-4o-mini"
    now = datetime.utcnow().strftime("%Y-%m-%d")

    program = (context.get("program") or {}).get("name", "Rewards Program")
    tone = context.get("tone", "clear, direct, friendly")
    pillars = context.get("pillars", [])
    policy = context.get("policy", {})
    primary_cta = (context.get("content") or {}).get("cta_primary", "View tasks")
    secondary_cta = (context.get("content") or {}).get("cta_secondary", "Program details")

    policy_clauses = []
    if policy.get("disclose_eligibility"): policy_clauses.append("Disclose eligibility where applicable.")
    if policy.get("no_unverifiable_claims"): policy_clauses.append("No unverifiable or guaranteed outcome claims.")
    if policy.get("privacy") == "minimize_pii": policy_clauses.append("Do not include PII.")
    if policy.get("fraud_escalation"): policy_clauses.append("Do not reveal exploitation paths; avoid fraud guidance.")

    system = (
        f"You create B2B content for '{program}'. "
        f"Write with this tone: {tone}. "
        "Use short sentences. Avoid ambiguous words and jargon. Be specific and actionable. "
        "Return clean markdown only."
    )

    user_payload = {
        "date": now,
        "kind": idea.get("kind"),              # 'copy' or 'video'
        "idea_title": idea.get("title"),
        "angle": idea.get("angle"),
        "cta_primary": primary_cta,
        "cta_secondary": secondary_cta,
        "pillars": pillars,
        "policy_directives": policy_clauses,
        "trend": {
            "title": trend.get("title"),
            "country": trend.get("country") or trend.get("locale"),
            "rank": trend.get("rank"),
            "views": trend.get("views"),
            "hashtags": trend.get("hashtags"),
            "url": trend.get("url"),
        },
        "requirements": {
            "sections_for_copy": ["Headline", "Why it matters", "3 Actions", "CTA"],
            "sections_for_video": ["Hook (0–3s)", "Body (4–24s)", "CTA (25–30s)"],
            "length": {"copy": "120–180 words", "video": "~30 seconds"}
        }
    }

    user_instructions = (
        "Expand the idea into content aligned with the policy directives and pillars.\n"
        "If kind='copy': produce sections Headline, Why it matters, 3 Actions, CTA.\n"
        "If kind='video': produce sections Hook (0–3s), Body (4–24s), CTA (25–30s).\n"
        "Use the primary CTA unless the secondary CTA fits better.\n"
        "Be concrete and compliant. No promises; no ambiguous wording."
    )

    resp = client.chat.completions.create(
        model=model,
        temperature=0.2,
        max_tokens=500,
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": f"{user_instructions}\n\nCONTEXT:\n{context}\n\nDATA:\n{user_payload}"},
        ],
    )
    text = (resp.choices[0].message.content or "").strip()
    if not text:
        raise RuntimeError("OpenAI returned empty content.")
    return text
