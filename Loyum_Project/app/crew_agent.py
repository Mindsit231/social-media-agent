# app/crew_agent.py
from crewai import Agent, LLM
from .config import settings

def build_llm():
    return LLM(model=settings.openai_model, api_key=settings.openai_api_key, temperature=0)

def build_trend_agent(trends_tool):
    llm = build_llm()
    return Agent(
        role="TikTok Trend Miner",
        goal="Start the Apify run and return normalized trend items for downstream agents.",
        backstory=(
            "You coordinate a data-mining tool that fetches TikTok trends and outputs strict JSON. "
            "Use the provided tool only; do not invent data."
        ),
        llm=llm,
        tools=[trends_tool],
        allow_delegation=False,
        verbose=False,
    )
