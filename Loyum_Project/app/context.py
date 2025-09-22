# app/context.py
"""
Default JSON Context Extractor "voice" for the Vendor Rewards system.
You can paste/override this JSON in the UI sidebar.
"""

DEFAULT_CONTEXT = {
    "program": {
        "name": "BoostRewards",
        "tiers": ["Bronze", "Silver", "Gold", "Platinum"],
        "rewards": [
            "points",
            "badges",
            "fee_credits",
            "ad_credits",
            "cash_back",
            "shipping_subsidies",
            "early_payout"
        ]
    },
    "audience": {
        "primary": "vendors",
        "segments": ["new", "growing", "top_tier"],
        "regions": ["NG", "GH", "KE"]
    },
    "policy": {
        "disclose_eligibility": True,
        "no_unverifiable_claims": True,
        "privacy": "minimize_pii",
        "fraud_escalation": True
    },
    "tone": "clear, direct, friendly",
    "pillars": ["clarity", "progress", "value", "support"],
    "kpis": ["retention", "quality_score", "on_time_ship", "gmv", "adoption"],
    "content": {
        "cta_primary": "View tasks",
        "cta_secondary": "Program details",
        "example_banner": "You are Gold. Ship 15 more orders on time this week to reach Platinum and unlock 2× ad credit.",
        "example_email_subject": "Your BoostRewards progress: 85% to Platinum",
        "example_sms": "You are 5 points from Silver. Add attributes for 3 listings to unlock a fee credit."
    }
}
