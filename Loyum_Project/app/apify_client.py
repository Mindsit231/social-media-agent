# app/apify_client.py
import json
from typing import Any, Dict, List, Optional
import requests
from .config import settings

def _auth_params() -> Dict[str, str]:
    return {"token": settings.apify_token}

def _headers() -> Dict[str, str]:
    return {"Content-Type": "application/json"}

def start_actor_run_wait(actor_id: str, actor_input: Dict[str, Any], wait_secs: int = 120) -> Dict[str, Any]:
    """Start actor and let Apify wait server-side for completion."""
    url = f"{settings.api_base}/acts/{actor_id}/runs"
    params = {**_auth_params(), "waitForFinish": str(wait_secs)}
    resp = requests.post(url, params=params, headers=_headers(), json=actor_input or {}, timeout=wait_secs + 60)
    resp.raise_for_status()
    return resp.json().get("data", {})

def start_actor_run(actor_id: str, actor_input: Dict[str, Any]) -> Dict[str, Any]:
    url = f"{settings.api_base}/acts/{actor_id}/runs"
    resp = requests.post(url, params=_auth_params(), headers=_headers(), data=json.dumps(actor_input or {}), timeout=60)
    resp.raise_for_status()
    return resp.json().get("data", {})

def get_run(run_id: str) -> Dict[str, Any]:
    url = f"{settings.api_base}/actor-runs/{run_id}"
    resp = requests.get(url, params=_auth_params(), timeout=60)
    resp.raise_for_status()
    return resp.json().get("data", {})

def fetch_items_for_run(run_id: str) -> List[Dict[str, Any]]:
    """Fetch dataset items bound to a specific run id."""
    url = f"{settings.api_base}/actor-runs/{run_id}/dataset/items"
    resp = requests.get(url, params={**_auth_params(), "clean": "true"}, timeout=60)
    resp.raise_for_status()
    return resp.json()

def fetch_dataset_items(dataset_id: str, limit: Optional[int] = None) -> List[Dict[str, Any]]:
    params = {"clean": "true"}
    if limit:
        params["limit"] = str(limit)
    url = f"{settings.api_base}/datasets/{dataset_id}/items"
    resp = requests.get(url, params={**params, **_auth_params()}, timeout=60)
    resp.raise_for_status()
    return resp.json()
