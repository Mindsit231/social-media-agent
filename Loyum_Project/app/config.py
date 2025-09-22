import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Settings:
    # Apify
    apify_token: str = os.getenv("APIFY_TOKEN", "")
    apify_actor_id: str = os.getenv("APIFY_ACTOR_ID", "clockworks~tiktok-trends-scraper")
    default_country: str = os.getenv("APP_COUNTRY", "NG")
    default_language: str = os.getenv("APP_LANGUAGE", "en")
    api_base: str = "https://api.apify.com/v2"
    poll_interval_sec: int = 2
    max_wait_sec: int = 180

    # LLM / CrewAI
    openai_api_key: str = os.getenv("OPENAI_API_KEY", "")
    openai_model: str = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    def validate(self):
        if not self.apify_token:
            raise RuntimeError("APIFY_TOKEN is not set. Add it to your environment or .env file.")

settings = Settings()
