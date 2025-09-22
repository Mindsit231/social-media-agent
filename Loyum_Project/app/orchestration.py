# app/orchestration.py
from crewai import Crew, Task
from .tools.trends_tool import TrendsTool
from .crew_agent import build_trend_agent

def build_trend_miner_crew():
    tool = TrendsTool()
    agent = build_trend_agent(tool)
    task = Task(
        description="Use the TrendsTool to start an Apify run and return a JSON with keys: run, dataset_id, items, normalized.",
        expected_output="Strict JSON only.",
        agent=agent,
        output_json=True,
    )
    return Crew(agents=[agent], tasks=[task], verbose=False)
