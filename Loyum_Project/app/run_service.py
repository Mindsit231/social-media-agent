# app/run_service.py
from typing import Any, Dict, Optional, Tuple, List
import json
import importlib
from .config import settings
from .apify_client import start_actor_run_wait, fetch_items_for_run
from .normalizer import normalize_items

MIN_TARGET = 20
SEED_HASHTAGS = ["fyp", "viral", "trending", "dance", "music", "comedy", "news", "Nigeria", "funny", "pets"]

def _dataset_id(run: Dict[str, Any]) -> Optional[str]:
    return run.get("defaultDatasetId") or run.get("datasetId")

def _broaden_actor_input(base: Dict[str, Any], limit: Optional[int]) -> Dict[str, Any]:
    broadened = dict(base or {})
    broadened["includeComments"] = False
    broadened["discover"] = broadened.get("discover", True)
    max_hint = 250
    try:
        broadened["maxPosts"] = max(int(broadened.get("maxPosts") or 0), max_hint)
    except Exception:
        broadened["maxPosts"] = max_hint
    if "resultsPerPage" in broadened:
        try:
            broadened["resultsPerPage"] = max(int(broadened.get("resultsPerPage") or 0), max_hint)
        except Exception:
            broadened["resultsPerPage"] = max_hint
    if "perQueryLimit" in broadened:
        try:
            broadened["perQueryLimit"] = max(int(broadened.get("perQueryLimit") or 0), 50)
        except Exception:
            broadened["perQueryLimit"] = 50
    return broadened

def _direct_run(actor_id: str, actor_input: Dict[str, Any], limit: Optional[int]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    final_run = start_actor_run_wait(actor_id, actor_input, wait_secs=min(settings.max_wait_sec, 120))
    status = (final_run.get("status") or "").upper()
    if status != "SUCCEEDED":
        raise RuntimeError(f"Actor run ended with status: {status or 'UNKNOWN'}")
    run_id = final_run["id"]
    items = fetch_items_for_run(run_id)
    if limit and limit > 0:
        items = items[:limit]
    return final_run, items

def _fanout_by_seeds(actor_id: str, limit_per_seed: int = 80) -> List[Dict[str, Any]]:
    merged: List[Dict[str, Any]] = []
    for tag in SEED_HASHTAGS:
        try:
            actor_input = {"hashtags": [tag], "includeComments": False, "maxPosts": max(60, limit_per_seed)}
            run = start_actor_run_wait(actor_id, actor_input, wait_secs=min(settings.max_wait_sec, 120))
            if (run.get("status") or "").upper() != "SUCCEEDED":
                continue
            extra = fetch_items_for_run(run["id"])
            if not extra:
                continue
            merged.extend(extra)
            if len(merged) >= MIN_TARGET:
                break
        except Exception:
            continue
    seen = set()
    out: List[Dict[str, Any]] = []
    for it in merged:
        k = it.get("id") or (it.get("url") or it.get("shareUrl") or it.get("videoUrl") or "").strip()
        if not k:
            out.append(it); continue
        if k in seen:
            continue
        seen.add(k); out.append(it)
    return out

def _maybe_retry_broader_with_fanout(
    actor_id: str,
    actor_input: Dict[str, Any],
    limit: Optional[int],
    first_run: Dict[str, Any],
    first_items: List[Dict[str, Any]],
    debug: Dict[str, Any],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    if len(first_items) >= MIN_TARGET:
        return first_run, first_items
    broadened = _broaden_actor_input(actor_input, limit)
    debug["strategies_tried"].append({"mode": "broadened", "input": broadened})
    try:
        run2, items2 = _direct_run(actor_id, broadened, limit=None)
        merged = list(first_items) + [x for x in items2 if x not in first_items]
        if len(merged) >= MIN_TARGET:
            return run2, merged
        debug["strategies_tried"].append({"mode": "seed_fanout"})
        seed_items = _fanout_by_seeds(actor_id, limit_per_seed=80)
        merged2 = merged + [x for x in seed_items if x not in merged]
        return run2, merged2
    except Exception as e:
        debug.setdefault("errors", []).append(f"retry_broadened: {repr(e)}")
        try:
            debug["strategies_tried"].append({"mode": "seed_fanout"})
            seed_items = _fanout_by_seeds(actor_id, limit_per_seed=80)
            merged2 = list(first_items) + [x for x in seed_items if x not in first_items]
            return first_run, merged2
        except Exception as e2:
            debug.setdefault("errors", []).append(f"seed_fanout: {repr(e2)}")
            return first_run, first_items

def run_and_fetch(actor_id: str, actor_input: Dict[str, Any], limit: Optional[int] = None) -> Dict[str, Any]:
    actor_id = actor_id or settings.apify_actor_id
    actor_input = actor_input or {"discover": True, "includeComments": False, "maxPosts": max(120, limit or 0)}
    debug: Dict[str, Any] = {"strategies_tried": [], "errors": []}

    try:
        importlib.import_module("crewai")  # noqa: F401
        orchestration = importlib.import_module("app.orchestration")
        debug["strategies_tried"].append({"mode": "crewai"})
        crew = orchestration.build_trend_miner_crew()
        result = crew.kickoff(inputs={"actor_id": actor_id, "actor_input": actor_input, "limit": limit or 0})
        if isinstance(result, str):
            start = result.find("{"); end = result.rfind("}")
            result = json.loads(result[start:end+1])
        if isinstance(result, dict) and {"run", "items", "normalized"} <= set(result.keys()):
            return result
    except Exception as e:
        debug["errors"].append(f"crewai_path: {repr(e)}")

    debug["strategies_tried"].append({"mode": "direct_wait_by_run", "input": actor_input})
    try:
        final_run, items = _direct_run(actor_id, actor_input, limit)
    except Exception as e:
        return {"run": {"status": "FAILED", "error": repr(e)}, "dataset_id": None, "items": [], "normalized": [], "debug": {**debug, "fatal": True}}

    final_run2, items2 = _maybe_retry_broader_with_fanout(actor_id, actor_input, limit, final_run, items, debug)
    normalized = normalize_items(items2)
    payload = {
        "run": final_run2,
        "dataset_id": _dataset_id(final_run2),
        "items": items2,
        "normalized": normalized,
        "debug": debug,
    }
    return payload
