# app/tools/trends_tool.py
import json, time, re
from typing import Any, Dict, List, Optional
from crewai.tools import BaseTool
from ..config import settings
from ..apify_client import start_actor_run, get_run, fetch_dataset_items
from ..normalizer import normalize_items

MIN_TARGET = 30
TOP_HASHTAGS = 10
PER_TAG_LIMIT = 50

SEED_HASHTAGS = [
    "fyp", "viral", "trending", "comedy", "music",
    "dance", "news", "Nigeria", "tech", "funny"
]

TAG_RE = re.compile(r"/tag/([^/?#]+)", re.I)

def _poll(run_id: str) -> Dict[str, Any]:
    start_ts = time.time()
    while True:
        run = get_run(run_id)
        status = (run.get("status") or "").lower()
        if status in ("succeeded", "failed", "aborted", "timed-out"):
            return run
        if time.time() - start_ts > settings.max_wait_sec:
            return run
        time.sleep(settings.poll_interval_sec)

def _dataset_id(run: Dict[str, Any]) -> Optional[str]:
    return run.get("defaultDatasetId") or run.get("datasetId")

def _start_and_fetch(actor_id: str, actor_input: Dict[str, Any], per_tag_limit: int) -> List[Dict[str, Any]]:
    run = start_actor_run(actor_id, actor_input)
    run = _poll(run["id"])
    dsid = _dataset_id(run)
    if not dsid:
        return []
    items = fetch_dataset_items(dsid, limit=per_tag_limit)
    return items or []

def _extract_tags(items: List[Dict[str, Any]]) -> List[str]:
    tags: List[str] = []
    for it in items:
        hs = it.get("hashtags") or it.get("tags")
        if isinstance(hs, list):
            for h in hs:
                if isinstance(h, str):
                    h = h.lstrip("#").strip()
                    if h and h not in tags:
                        tags.append(h)
                elif isinstance(h, dict):
                    name = (h.get("name") or h.get("hashtag") or h.get("tag") or "").strip("# ")
                    if name and name not in tags:
                        tags.append(name)
        for key in ("url", "shareUrl", "videoUrl"):
            u = (it.get(key) or "").strip()
            if not u:
                continue
            m = TAG_RE.search(u)
            if m:
                t = m.group(1)
                if t and t not in tags:
                    tags.append(t)
    return tags

class TrendsTool(BaseTool):
    name: str = "TrendsTool"
    description: str = "Start an Apify run to fetch TikTok trends, normalize, and return merged items."

    def _run(self, *args, **kwargs) -> str:
        return self.run(*args, **kwargs)

    def run(self, actor_id: Optional[str] = None, actor_input: Optional[Dict[str, Any]] = None,
            limit: Optional[int] = None) -> str:
        actor_id = actor_id or settings.apify_actor_id
        actor_input = actor_input or {"discover": True, "includeComments": False, "maxPosts": max(120, limit or 0)}
        debug: Dict[str, Any] = {"strategies_tried": [], "errors": [], "fallback_errors": []}

        debug["strategies_tried"].append({"mode": "primary", "input": actor_input})
        try:
            items = _start_and_fetch(actor_id, actor_input, per_tag_limit=max(PER_TAG_LIMIT, limit or 0))
        except Exception as e:
            debug["errors"].append(f"primary: {repr(e)}")
            items = []

        merged: List[Dict[str, Any]] = list(items)

        if len(merged) < MIN_TARGET:
            cand_tags = _extract_tags(items)
            for it in items:
                for key in ("reason", "trendReason", "topic"):
                    v = it.get(key)
                    if isinstance(v, str):
                        t = v.strip("# ").replace(" ", "")
                        if t and t.lower() not in [x.lower() for x in cand_tags]:
                            cand_tags.append(t)
            cand_tags = cand_tags[:TOP_HASHTAGS]

            for tag in cand_tags:
                try:
                    debug["strategies_tried"].append({"mode": "per_tag", "tag": tag})
                    h_input = {"hashtags": [tag], "includeComments": False, "maxPosts": max(PER_TAG_LIMIT, 40)}
                    extra = _start_and_fetch(actor_id, h_input, per_tag_limit=max(PER_TAG_LIMIT, 40))
                    if extra:
                        merged.extend(extra)
                    if len(merged) >= MIN_TARGET:
                        break
                except Exception as e:
                    debug["fallback_errors"].append(f"{tag}: {repr(e)}")
                    continue

        if len(merged) < 10:
            debug["strategies_tried"].append({"mode": "seed_fallback"})
            for tag in SEED_HASHTAGS:
                try:
                    h_input = {"hashtags": [tag], "includeComments": False, "maxPosts": max(PER_TAG_LIMIT, 40)}
                    extra = _start_and_fetch(actor_id, h_input, per_tag_limit=max(PER_TAG_LIMIT, 40))
                    if extra:
                        merged.extend(extra)
                    if len(merged) >= 10:
                        break
                except Exception as e:
                    debug["fallback_errors"].append(f"seed:{tag}: {repr(e)}")
                    continue

        seen = set()
        deduped: List[Dict[str, Any]] = []
        for it in merged:
            key = it.get("id") or (it.get("url") or it.get("shareUrl") or it.get("videoUrl") or "").strip()
            if not key:
                deduped.append(it)
                continue
            if key in seen:
                continue
            seen.add(key)
            deduped.append(it)
        merged = deduped

        normalized = normalize_items(merged)
        payload = {
            "run": {"id": None},
            "dataset_id": None,
            "items": merged,
            "normalized": normalized,
            "debug": debug,
        }
        try:
            first_run = start_actor_run(actor_id, actor_input)
            polled = _poll(first_run["id"])
            payload["dataset_id"] = _dataset_id(polled)
            payload["run"] = polled
        except Exception:
            pass

        return json.dumps(payload, ensure_ascii=False)
