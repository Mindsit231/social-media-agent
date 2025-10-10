from __future__ import annotations

import os
import re
from typing import Dict, List, Tuple

import httpx
import streamlit as st

from app.backend.schemas import (
    Idea,
    IdeasRequest,
    IdeasResponse,
    Post,
    PostsRequest,
    PostsResponse,
    Trend,
    TrendRequest,
    TrendSummaryItem,
    TrendMetrics,
    TrendsResponse,
)
from app.frontend import components
from app.frontend.state import SessionState
import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).parent.parent))

BACKEND_URL = os.getenv("BACKEND_URL", f"http://localhost:{os.getenv('BACKEND_PORT', '8000')}")


def get_state() -> SessionState:
    if "app_state" not in st.session_state:
        st.session_state.app_state = SessionState()
    return st.session_state.app_state


def get_cache() -> Dict[str, Dict[str, object]]:
    if "platform_cache" not in st.session_state:
        st.session_state.platform_cache = {}
    return st.session_state.platform_cache


def _platform_cache_defaults() -> Dict[str, object]:
    return {
        "summary": None,
        "items": [],
        "ideas": {},
        "posts": {},
        "trends_debug": {},
        "topic_ideas": {},
        "topic_errors": {},
    }


def reset_for_platform(state: SessionState, platform: str) -> None:
    state.platform = platform
    state.selected_trend = None
    state.selected_idea = None
    state.posts = None
    cache = get_cache().setdefault(platform, _platform_cache_defaults())
    state.trends = None
    cached_summary = cache.get("summary")
    state.trend_summary = cached_summary if isinstance(cached_summary, str) else None
    state.ideas = None
    cached_items = cache.get("items") or []
    state.trend_items = [TrendSummaryItem.model_validate(item) for item in cached_items]
    cached_topic_ideas = cache.get("topic_ideas") or {}
    state.ideas_by_topic = {
        topic: [Idea.model_validate(item) for item in ideas]
        for topic, ideas in cached_topic_ideas.items()
        if isinstance(ideas, list)
    }
    cached_topic_errors = cache.get("topic_errors") or {}
    state.topic_errors = {
        topic: str(message)
        for topic, message in cached_topic_errors.items()
        if isinstance(topic, str) and isinstance(message, str)
    }
    state.loading_topic = None
    state.topic_trends = {}
    for topic in state.ideas_by_topic.keys():
        get_or_create_topic_trend(state, topic)


def extract_summary_topics(summary: str) -> List[Tuple[str, str]]:
    topics: List[Tuple[str, str]] = []
    for raw_line in summary.splitlines():
        cleaned = raw_line.strip().lstrip("-").strip()
        if not cleaned:
            continue
        cleaned = re.sub(r"^\d+\.\s*", "", cleaned)
        parts = re.split(r"\s*[—\-:]\s*", cleaned, maxsplit=1)
        title = parts[0].strip()
        if not title:
            continue
        count = parts[1].strip() if len(parts) > 1 else ""
        topics.append((title, count))
    return topics


def slugify_topic(topic: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", topic.lower())
    slug = slug.strip("-")
    return slug or "topic"


def get_or_create_topic_trend(state: SessionState, topic: str) -> Trend:
    if topic not in state.topic_trends:
        state.topic_trends[topic] = Trend(
            id=slugify_topic(topic),
            title=topic,
            url=None,
            metrics=TrendMetrics(),
            raw={"source": "summary", "topic": topic},
        )
    return state.topic_trends[topic]


def fetch_trends(state: SessionState, platform: str, force: bool = False) -> None:
    cache = get_cache().setdefault(platform, _platform_cache_defaults())
    if not force and isinstance(cache.get("summary"), str):
        state.trend_summary = cache["summary"]  # type: ignore[assignment]
        state.last_trends_debug = cache.get("trends_debug", {})  # type: ignore[assignment]
        cached_items = cache.get("items") or []
        state.trend_items = [TrendSummaryItem.model_validate(item) for item in cached_items]
        return

    try:
        response = httpx.post(
            f"{BACKEND_URL}/trends/fetch",
            json=TrendRequest(platform=platform, limit=5).model_dump(),
            timeout=120,
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        st.error(f"Failed to fetch trends: {exc}")
        return

    payload = response.json()
    data = TrendsResponse.model_validate(payload)
    state.trends = None
    state.trend_summary = data.summary
    state.trend_items = data.items
    state.ideas_by_topic = {}
    state.topic_errors = {}
    state.loading_topic = None
    state.topic_trends = {}
    state.last_trends_debug = data.debug or {}
    cache["summary"] = data.summary
    cache["items"] = [item.model_dump() for item in data.items]
    cache["trends_debug"] = state.last_trends_debug
    cache["ideas"] = cache.get("ideas", {})
    cache["posts"] = cache.get("posts", {})
    cache.setdefault("topic_ideas", {})
    cache.setdefault("topic_errors", {})


def generate_ideas_for_topic(
    state: SessionState, platform: str, topic: str, force: bool = False
) -> None:
    cache = get_cache().setdefault(platform, _platform_cache_defaults())
    topic_ideas_cache: Dict[str, List[Dict[str, object]]] = cache.setdefault(
        "topic_ideas", {}
    )  # type: ignore[assignment]
    topic_errors_cache: Dict[str, str] = cache.setdefault("topic_errors", {})  # type: ignore[assignment]

    if not force and topic in topic_ideas_cache:
        stored = topic_ideas_cache[topic]
        state.ideas_by_topic[topic] = [Idea.model_validate(item) for item in stored]
        cached_error = topic_errors_cache.get(topic)
        if cached_error:
            state.topic_errors[topic] = cached_error
        else:
            state.topic_errors.pop(topic, None)
        trend_ref = get_or_create_topic_trend(state, topic)
        state.selected_trend = trend_ref
        return

    try:
        request = IdeasRequest(platform=platform, topic=topic)
        response = httpx.post(
            f"{BACKEND_URL}/ideas/generate",
            json=request.model_dump(exclude_none=True),
            timeout=60,
        )
        response.raise_for_status()
    except httpx.HTTPError:
        message = "Failed to generate ideas. Try again."
        state.topic_errors[topic] = message
        topic_errors_cache[topic] = message
        state.ideas_by_topic.pop(topic, None)
        return

    payload = response.json()
    data = IdeasResponse.model_validate(payload)
    state.ideas_by_topic[topic] = data.ideas
    state.topic_errors.pop(topic, None)
    topic_ideas_cache[topic] = [idea.model_dump() for idea in data.ideas]
    topic_errors_cache.pop(topic, None)
    state.last_ideas_debug = data.debug or {}
    trend_ref = get_or_create_topic_trend(state, topic)
    state.selected_trend = trend_ref
    state.selected_idea = None
    state.posts = None
    state.ideas = data.ideas

    if not data.ideas:
        message = "No ideas generated—try again."
        state.topic_errors[topic] = message
        topic_errors_cache[topic] = message


def generate_ideas(state: SessionState, platform: str, trend: Trend, force: bool = False) -> None:
    cache = get_cache().setdefault(platform, _platform_cache_defaults())
    ideas_cache: Dict[str, List[Idea]] = cache.setdefault("ideas", {})  # type: ignore[assignment]
    debug_cache: Dict[str, Dict[str, object]] = cache.setdefault("ideas_debug", {})  # type: ignore[assignment]
    if not force and trend.id in ideas_cache:
        state.ideas = ideas_cache[trend.id]
        state.last_ideas_debug = debug_cache.get(trend.id, {})
        return

    try:
        request = IdeasRequest(platform=platform, trend=trend)
        response = httpx.post(f"{BACKEND_URL}/ideas/generate", json=request.model_dump(), timeout=60)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        st.error(f"Failed to generate ideas: {exc}")
        return

    payload = response.json()
    data = IdeasResponse.model_validate(payload)
    state.ideas = data.ideas
    state.last_ideas_debug = data.debug or {}
    ideas_cache[trend.id] = data.ideas
    debug_cache[trend.id] = state.last_ideas_debug
    if not data.ideas:
        st.info("No ideas generated—try again.")


def generate_posts(state: SessionState, platform: str, idea: Idea, force: bool = False) -> None:
    cache = get_cache().setdefault(platform, _platform_cache_defaults())
    posts_cache: Dict[Tuple[str, str], List[Post]] = cache.setdefault("posts", {})  # type: ignore[assignment]
    debug_cache: Dict[Tuple[str, str], Dict[str, object]] = cache.setdefault("posts_debug", {})  # type: ignore[assignment]
    key = (state.selected_trend.id if state.selected_trend else idea.id, idea.id)
    if not force and key in posts_cache:
        state.posts = posts_cache[key]
        state.last_posts_debug = debug_cache.get(key, {})
        return

    try:
        request = PostsRequest(platform=platform, idea=idea, count=3)
        response = httpx.post(f"{BACKEND_URL}/posts/generate", json=request.model_dump(), timeout=60)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        st.error(f"Failed to generate posts: {exc}")
        return

    payload = response.json()
    data = PostsResponse.model_validate(payload)
    state.posts = data.posts
    state.last_posts_debug = data.debug or {}
    posts_cache[key] = data.posts
    debug_cache[key] = state.last_posts_debug
    if not data.posts:
        st.info("No posts generated—try again.")


def select_topic_idea(state: SessionState, platform: str, topic: str, idea: Idea) -> None:
    state.selected_trend = get_or_create_topic_trend(state, topic)
    select_idea(state, platform, idea)


def main() -> None:
    st.set_page_config(page_title="Trend Agents", layout="wide")
    state = get_state()
    get_cache()

    st.sidebar.title("Control Center")
    platform = st.sidebar.selectbox("Platform", ["TikTok", "X", "Facebook"], index=0)
    normalized_platform = platform.lower()
    if state.platform != normalized_platform:
        reset_for_platform(state, normalized_platform)

    fetch_clicked = st.sidebar.button("Fetch Top 5 Trends")
    regenerate_clicked = st.sidebar.button("Regenerate Trends")
    debug_enabled = st.sidebar.toggle("Show debug payloads", value=state.debug_enabled)
    state.debug_enabled = debug_enabled

    if fetch_clicked:
        fetch_trends(state, normalized_platform)
    elif regenerate_clicked:
        fetch_trends(state, normalized_platform, force=True)

    if state.trend_summary is None:
        st.info("Choose a platform and fetch trends to begin.")
        return

    st.header("Top Trends")
    st.subheader(f"Top 10 {platform} Trends (Summary)")
    topics = extract_summary_topics(state.trend_summary or "")
    if not topics:
        st.markdown(state.trend_summary)
    else:
        for idx, (title, count) in enumerate(topics, start=1):
            label = f"{idx}. {title}"
            if count:
                label = f"{label} — {count}"
            if st.button(label, key=f"summary-topic-{normalized_platform}-{idx}"):
                with st.spinner(f"Generating ideas for {title}..."):
                    generate_ideas_for_topic(state, normalized_platform, title)
            if title in state.topic_errors:
                st.error(state.topic_errors[title])
            if title in state.ideas_by_topic:
                components.render_idea_cards(
                    state.ideas_by_topic[title],
                    lambda idea, topic=title: select_topic_idea(
                        state, normalized_platform, topic, idea
                    ),
                )

    st.subheader("Trending items")
    if state.trend_items:
        for item in state.trend_items:
            st.markdown(f"- **{item.title}** — {item.display_count}")
    else:
        st.caption("No trends found.")

    if state.posts:
        st.subheader("Generated posts")
        components.render_post_cards(state.posts)

    if state.debug_enabled and state.last_trends_debug:
        components.render_debug_payload("Last Apify payload", state.last_trends_debug)


def select_idea(state: SessionState, platform: str, idea: Idea) -> None:
    state.selected_idea = idea
    generate_posts(state, platform, idea)


if __name__ == "__main__":
    main()