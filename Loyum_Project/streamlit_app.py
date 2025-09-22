import streamlit as st
from app.ui import render_app

st.set_page_config(page_title="Agent 1 · TikTok Trend Miner (CrewAI)", page_icon="📈", layout="wide")
render_app()