# app/normalizer.py
from typing import Any, Dict, List, Optional
from urllib.parse import unquote

def _get_first(*vals):
    for v in vals:
        if v is not None:
            return v
    return None

def _safe_int(x: Any) -> Optional[int]:
    try:
        if x is None:
            return None
        if isinstance(x, str):
            xs = x.strip()
            if xs.lower() in ("nan", ""):
                return None
            # allow float-like strings
            return int(float(xs))
        return int(x)
    except Exception:
        return None

def _clean_url(u: Optional[str]) -> Optional[str]:
    if not u:
        return None
    u = u.strip()
    if not u:
        return None
    return unquote(u)

def normalize_items(raw_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    norm: List[Dict[str, Any]] = []
    for it in raw_items:
        title = _get_first(it.get("title"), it.get("text"), it.get("desc"))
        url = _get_first(it.get("url"), it.get("videoUrl"), it.get("shareUrl"))
        reason = _get_first(it.get("reason"), it.get("trendReason"))
        rank = _get_first(it.get("rank"), it.get("order"))
        views = _get_first(it.get("viewCount"), it.get("views"), it.get("playCount"))
        likes = _get_first(it.get("likeCount"), it.get("likes"), it.get("diggCount"))
        comments = _get_first(it.get("commentCount"), it.get("comments"))
        shares = _get_first(it.get("shareCount"), it.get("shares"))
        topic = _get_first(it.get("topic"), it.get("category"))
        locale = _get_first(it.get("locale"), it.get("country"), it.get("region"))

        norm.append({
            "title": (title or "").strip(),
            "url": _clean_url(url),
            "reason": (reason or None),
            "metrics": {
                "views": _safe_int(views),
                "likes": _safe_int(likes),
                "comments": _safe_int(comments),
                "shares": _safe_int(shares),
                "rank": _safe_int(rank),
            },
            "topic": topic,
            "locale": locale,
            "raw": it,
        })

    def sort_key(x: Dict[str, Any]):
        r = x["metrics"].get("rank")
        v = x["metrics"].get("views")
        r = 10**9 if r is None else r
        v = -1 if v is None else v
        return (r, -v)

    norm.sort(key=sort_key)
    return norm
