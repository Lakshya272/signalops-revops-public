from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent
REPO_ROOT = BACKEND_DIR.parent
ENV_PATH = BACKEND_DIR / ".env"

if ENV_PATH.exists():
    load_dotenv(ENV_PATH, override=False)
elif (REPO_ROOT / ".env").exists():
    load_dotenv(REPO_ROOT / ".env", override=False)


@dataclass(frozen=True)
class Settings:
    gemini_api_key: str
    tavily_api_key: str
    hubspot_access_token: str
    hubspot_portal_id: str
    hubspot_app_base_url: str
    slack_webhook_url: str
    sec_user_agent: str
    cors_origins: list[str]
    db_path: Path
    cache_dir: Path

    @property
    def hubspot_enabled(self) -> bool:
        return bool(self.hubspot_access_token)

    @property
    def slack_enabled(self) -> bool:
        return bool(self.slack_webhook_url)

    def hubspot_company_url(self, company_id: str) -> str:
        base = self.hubspot_app_base_url.rstrip("/")
        return f"{base}/contacts/{self.hubspot_portal_id}/record/0-2/{company_id}"

    def hubspot_contact_url(self, contact_id: str) -> str:
        base = self.hubspot_app_base_url.rstrip("/")
        return f"{base}/contacts/{self.hubspot_portal_id}/record/0-1/{contact_id}"


def load_settings() -> Settings:
    raw_cors = os.getenv("CORS_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000")
    cors_list = [o.strip().rstrip("/") for o in raw_cors.split(",") if o.strip()]
    data_dir = BACKEND_DIR / "data"
    cache_dir = BACKEND_DIR / "cache"
    data_dir.mkdir(parents=True, exist_ok=True)
    cache_dir.mkdir(parents=True, exist_ok=True)

    return Settings(
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        hubspot_access_token=os.getenv("HUBSPOT_ACCESS_TOKEN", "").strip(),
        hubspot_portal_id=os.getenv("HUBSPOT_PORTAL_ID", "").strip(),
        hubspot_app_base_url=os.getenv("HUBSPOT_APP_BASE_URL", "https://app.hubspot.com").strip(),
        slack_webhook_url=os.getenv("SLACK_WEBHOOK_URL", "").strip(),
        sec_user_agent=os.getenv(
            "SEC_USER_AGENT", "SignalOpsRevOps/1.0 (revops@example.com)"
        ).strip(),
        cors_origins=cors_list,
        db_path=data_dir / "signalops.db",
        cache_dir=cache_dir,
    )


settings = load_settings()
