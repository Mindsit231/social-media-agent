# app/ui.py
import os
import re
import json
import math
import pandas as pd
import streamlit as st

from .config import settings
from .run_service import run_and_fetch
from .context import DEFAULT_CONTEXT
from .idea_generator import propose_ideas_for_trend, generate_content_for_idea


# ---------- Helpers ----------

def _preset(name: str, max_items: int):
    if name == "discover":
        return {"discover": True, "includeComments": False, "maxPosts": max(120, max_items)}
    if name == "global":
        return {"discover": True, "includeComments": False, "country": None, "language": None, "maxPosts": max(200, max_items)}
    if name == "agro":
        return {
            "queries": ["rewards", "seller tips", "marketplace", "delivery", "listings"],
            "perQueryLimit": 50,
            "includeComments": False,
            "maxPosts": max(250, max_items),
        }
    return {}


def _hashtags_to_str(val):
    if isinstance(val, list):
        out = []
        for v in val:
            if isinstance(v, str):
                out.append(v.lstrip("#"))
            elif isinstance(v, dict):
                name = v.get("name") or v.get("hashtag") or v.get("tag")
                if name:
                    out.append(str(name).lstrip("#"))
        return " ".join("#" + h for h in out[:5]) if out else ""
    if isinstance(val, str):
        parts = re.split(r"[,\s]+", val.strip())
        parts = [p for p in parts if p]
        return " ".join("#" + p.lstrip("#") for p in parts[:5]) if parts else ""
    return ""


def _safe_int(val):
    try:
        if val is None:
            return 0
        if isinstance(val, float) and math.isnan(val):
            return 0
        return int(float(val))
    except Exception:
        return 0


def _nav(view: str, **kw):
    for k, v in kw.items():
        st.session_state[k] = v
    st.session_state["view"] = view
    st.experimental_rerun()


def _is_hashtag_shell_url(u: str) -> bool:
    u = (u or "").lower()
    return ("ads.tiktok.com" in u) and ("/hashtag" in u)


def _looks_like_video_url(u: str) -> bool:
    u = (u or "").lower()
    return ("/video/" in u) or ("tiktok.com/@") in u


def _fallback_title(row: dict) -> str:
    for k in ("title", "text", "desc", "raw.title", "raw.text", "raw.desc", "video.title", "video.desc"):
        v = row.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()[:160]
    cand = None
    for k in ("hashtags", "tags", "raw.hashtags", "raw.tags"):
        v = row.get(k)
        if isinstance(v, list) and v:
            for t in v:
                if isinstance(t, str) and t.strip():
                    cand = t.lstrip("#").strip(); break
                if isinstance(t, dict):
                    name = t.get("name") or t.get("hashtag") or t.get("tag")
                    if name: cand = str(name).lstrip("#").strip(); break
        elif isinstance(v, str) and v.strip():
            parts = re.split(r"[,\s]+", v.strip())
            if parts: cand = parts[0].lstrip("#")
        if cand: return f"#{cand[:60]}"
    for k in ("url", "shareUrl", "videoUrl", "raw.url", "raw.shareUrl", "raw.videoUrl", "video.url"):
        u = row.get(k)
        if isinstance(u, str) and u.strip():
            last = u.strip().split("/")[-1]
            last = re.sub(r"[?#].*$", "", last)
            if last: return last[:160]
    return "Untitled"


# ---------- Main UI ----------

def render_app():
    st.title("Agent 1 · Trend Miner → Idea Generator (Context-Aware)")
    st.caption("Top 10 trends → 10 ideas for each trend → expand any idea using OpenAI with your Context JSON voice.")

    # --- init session state ---
    if "view" not in st.session_state:
        st.session_state["view"] = "home"
    if "generated_content_cache" not in st.session_state:
        st.session_state["generated_content_cache"] = {}
    if "trends_for_ideas" not in st.session_state:
        st.session_state["trends_for_ideas"] = []
    if "context" not in st.session_state:
        st.session_state["context"] = DEFAULT_CONTEXT
    if "preset" not in st.session_state:
        st.session_state["preset"] = ""

    # --- sidebar ---
    with st.sidebar:
        st.header("Settings")

        actor_id = st.text_input("Apify Actor ID", value=settings.apify_actor_id)
        max_items = st.number_input("Max items to fetch per attempt", min_value=0, max_value=500, value=120, step=10)

        st.subheader("Context (JSON) – voice / policy / CTAs")
        ctx_text = st.text_area(
            "Paste/Adjust Context JSON",
            value=json.dumps(st.session_state["context"], ensure_ascii=False, indent=2),
            height=280,
        )
        try:
            context = json.loads(ctx_text)
            st.session_state["context"] = context
            st.caption("Context loaded ✅")
        except Exception:
            st.error("Invalid Context JSON. Using the last valid context.")

        st.subheader("Quick presets")
        colA, colB, colC = st.columns(3)
        if colA.button("Discover"):
            st.session_state["preset"] = "discover"
        if colB.button("Global"):
            st.session_state["preset"] = "global"
        if colC.button("Agro Topics"):
            st.session_state["preset"] = "agro"
        preset = st.session_state.get("preset", "")

        st.subheader("Actor input JSON (editable)")
        default_input = _preset(preset, max_items) if preset else {
            "queries": ["funny", "dance", "music", "comedy", "viral"],
            "perQueryLimit": 50,
            "includeComments": False,
            "maxPosts": max(200, max_items),
            "country": "NG",
            "language": "en"
        }
        raw_input_text = st.text_area(
            "Actor input JSON",
            value=json.dumps(default_input, indent=2),
            height=220,
            key="actor_input_text",
        )

        llm_ok = bool(settings.openai_api_key or os.getenv("OPENAI_API_KEY"))
        st.caption(f"LLM: {'✅ OpenAI configured' if llm_ok else '❌ Missing OPENAI_API_KEY'} · Model: {settings.openai_model or 'gpt-4o-mini'}")

    # --- views ---

    if st.session_state["view"] in ("home", "mined"):
        start = st.button("🚀 Start mining", type="primary", use_container_width=True)
        status = st.empty()

        if start:
            try:
                actor_input = json.loads(st.session_state["actor_input_text"])
            except Exception as ex:
                status.error("Invalid JSON in actor input.")
                st.exception(ex)
                return

            try:
                status.info("Running…")
                result = run_and_fetch(actor_id, actor_input, int(max_items))

                final_run = result["run"]
                items = result["items"]
                normalized = result["normalized"]
                ds = result.get("dataset_id", "")
                dbg = result.get("debug", {})

                status.success(f"Done. Items merged: {len(items)} · Dataset(last): {ds}")
                if dbg:
                    st.caption(f"Strategies tried: {dbg.get('strategies_tried')} · errors: {dbg.get('errors')}")

                # ---- combine normalized + raw; drop hashtag shells; keep video-like or metricful rows
                df_norm = pd.json_normalize(normalized)
                df_raw = pd.json_normalize(items, sep='.')

                rows = []
                max_len = max(len(df_norm), len(df_raw))
                for i in range(max_len):
                    n = df_norm.iloc[i].to_dict() if i < len(df_norm) else {}
                    r = df_raw.iloc[i].to_dict() if i < len(df_raw) else {}
                    merged = {**{f"raw.{k}": v for k, v in r.items()}, **n}
                    rows.append(merged)

                cleaned = []
                for row in rows:
                    u = row.get("url") or row.get("shareUrl") or row.get("videoUrl") \
                        or row.get("raw.url") or row.get("raw.shareUrl") or row.get("raw.videoUrl") or ""
                    if _is_hashtag_shell_url(u):
                        continue

                    views = (
                        row.get("metrics.views") or
                        row.get("viewCount") or row.get("views") or row.get("playCount") or
                        row.get("statistics.playCount") or row.get("stats.playCount") or row.get("video.playCount") or 0
                    )
                    likes = (
                        row.get("metrics.likes") or
                        row.get("likeCount") or row.get("likes") or row.get("diggCount") or
                        row.get("statistics.diggCount") or row.get("stats.diggCount") or 0
                    )
                    title = _fallback_title(row)

                    if not title and not views and not _looks_like_video_url(u):
                        continue

                    cleaned.append({
                        "title": str(title).strip()[:160] or "Untitled",
                        "url": str(u).strip(),
                        "country": (row.get("locale") or row.get("country") or row.get("region") or
                                    row.get("raw.locale") or row.get("raw.country") or row.get("raw.region") or "").strip(),
                        "rank": row.get("metrics.rank") or row.get("rank") or row.get("order") or row.get("trend.rank"),
                        "views": views or 0,
                        "likes": likes or 0,
                        "hashtags": row.get("hashtags") or row.get("tags") or row.get("raw.hashtags") or row.get("raw.tags"),
                    })

                if not cleaned:
                    st.warning("No real posts were returned by the actor. Try changing input (queries/country).")
                    return

                work = pd.DataFrame(cleaned)
                work["hashtags"] = work["hashtags"].apply(_hashtags_to_str)

                work = work[~((work["title"] == "") & (work["views"] == 0))]

                sort_cols, sort_asc = [], []
                if work["rank"].notna().any():
                    sort_cols.append("rank"); sort_asc.append(True)
                sort_cols.append("views"); sort_asc.append(False)
                work = work.sort_values(sort_cols, ascending=sort_asc)

                top10 = work.head(10).reset_index(drop=True)

                trends_for_ideas = []
                for i, r in top10.iterrows():
                    t = r.get("title") or _fallback_title(r.to_dict())
                    trends_for_ideas.append({
                        "pos": i + 1,
                        "title": str(t or "Untitled").strip()[:160],
                        "country": str(r.get("country") or "").strip(),
                        "rank": _safe_int(r.get("rank")),
                        "views": _safe_int(r.get("views")),
                        "likes": _safe_int(r.get("likes")),
                        "hashtags": str(r.get("hashtags") or "").strip(),
                        "url": str(r.get("url") or "").strip(),
                    })

                st.session_state["trends_for_ideas"] = trends_for_ideas
                st.session_state["final_run"] = final_run
                st.session_state["normalized_preview"] = normalized[:20]
                st.session_state["raw_preview"] = items[:5]
                _nav("mined")

            except Exception as ex:
                status.error(f"Error: {ex}")
                st.exception(ex)
                return

        if st.session_state["trends_for_ideas"]:
            trends_for_ideas = st.session_state["trends_for_ideas"]

            st.subheader("Top 10 TikTok posts (summary)")
            lines = []
            for it in trends_for_ideas:
                rank_str = str(it["rank"]) if it["rank"] not in (None, "") else "—"
                parts = [
                    f"**{it['pos']}. {it['title']}**",
                    f"Country: {it.get('country') or '—'}",
                    f"Rank: {rank_str}",
                    f"Views: {it.get('views',0):,}",
                    f"Likes: {it.get('likes',0):,}",
                    f"Hashtags: {it.get('hashtags') or '—'}",
                    f"Link: {it.get('url') or '—'}",
                ]
                lines.append("- " + " | ".join(parts))
            st.markdown("\n".join(lines))

            st.subheader("Idea Generator (10 ideas per trend — context-aware)")
            context = st.session_state["context"]

            for trend in trends_for_ideas:
                with st.expander(f"{trend['pos']}. {trend['title']}  •  Rank: {trend['rank'] or '—'}  •  Views: {trend['views']:,}"):
                    ideas = propose_ideas_for_trend(trend, context, n_ideas=10)  # ⟵ TEN ideas

                    # render in a 5x2 grid (10 total)
                    cols_per_row = 5
                    for start in range(0, len(ideas), cols_per_row):
                        row = ideas[start:start + cols_per_row]
                        cols = st.columns(cols_per_row)
                        for idx, idea in enumerate(row):
                            btn_label = f"{'📝' if idea['kind']=='copy' else '🎬'} {idea['title']}"
                            # stable key per trend+idea
                            idea_key = f"idea_{trend['pos']}_{start+idx}"
                            cols[idx].button(
                                btn_label,
                                key=idea_key,
                                on_click=_nav,
                                kwargs={
                                    "view": "content",
                                    "selected_trend": trend,
                                    "selected_idea": idea,
                                    "selected_key": idea_key,
                                },
                            )

            with st.expander("Preview normalized JSON (first 20)"):
                st.code(json.dumps(st.session_state.get("normalized_preview", []), ensure_ascii=False, indent=2))
            with st.expander("Raw items (first 5)"):
                st.code(json.dumps(st.session_state.get("raw_preview", []), ensure_ascii=False, indent=2))
            with st.expander("Apify run metadata"):
                st.json(st.session_state.get("final_run", {}))

    # CONTENT VIEW
    if st.session_state["view"] == "content":
        trend = st.session_state.get("selected_trend")
        idea = st.session_state.get("selected_idea")
        cache_key = st.session_state.get("selected_key")
        context = st.session_state["context"]

        if not trend or not idea or not cache_key:
            st.error("No selection found. Returning to ideas.")
            _nav("mined")
            return

        st.button("← Back to ideas", on_click=_nav, kwargs={"view": "mined"})
        st.markdown(f"### {idea['title']}")
        st.caption(f"Trend: {trend.get('title')} • Rank: {trend.get('rank') or '—'} • Views: {trend.get('views'):,}")

        cached = st.session_state["generated_content_cache"].get(cache_key)
        if cached:
            st.markdown(cached)
            return

        with st.spinner("Generating content with OpenAI…"):
            try:
                content_md = generate_content_for_idea(idea, trend, context)
                st.session_state["generated_content_cache"][cache_key] = content_md
                st.markdown(content_md)
            except Exception as e:
                err = f"**Error:** {e}"
                st.session_state["generated_content_cache"][cache_key] = err
                st.markdown(err)
