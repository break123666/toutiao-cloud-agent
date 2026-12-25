from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
PROMPTS_DIR = ROOT_DIR / "prompts"
OUTPUT_DIR = ROOT_DIR / "output"
LEDGER_PATH = DATA_DIR / "ledger.json"


def _load_dotenv_if_present() -> None:
    env_file = ROOT_DIR / ".env"
    if not env_file.exists():
        return
    for raw_line in env_file.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


@dataclass(frozen=True)
class LLMProvider:
    name: str
    base_url: str
    api_key: str
    model: str


@dataclass(frozen=True)
class EmailConfig:
    smtp_host: str
    smtp_port: int
    username: str
    password: str
    to_addr: str


@dataclass(frozen=True)
class AppConfig:
    primary_llm: LLMProvider
    fallback_llm: LLMProvider | None
    tavily_api_key: str
    email: EmailConfig


def load_config() -> AppConfig:
    _load_dotenv_if_present()

    primary = LLMProvider(
        name="primary",
        base_url=os.getenv("LLM_BASE_URL", "https://api-inference.modelscope.cn/v1").rstrip("/"),
        api_key=os.getenv("LLM_API_KEY", "").strip(),
        model=os.getenv("LLM_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash-1214:auto").strip(),
    )

    fb_url = os.getenv("FALLBACK_LLM_BASE_URL", "").strip().rstrip("/")
    fb_key = os.getenv("FALLBACK_LLM_API_KEY", "").strip()
    fb_model = os.getenv("FALLBACK_LLM_MODEL", "").strip()
    fallback = (
        LLMProvider(name="fallback", base_url=fb_url, api_key=fb_key, model=fb_model)
        if (fb_url and fb_key and fb_model)
        else None
    )

    gmail_user = os.getenv("GMAIL_USER", "").strip()
    gmail_pass = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    gmail_to = os.getenv("GMAIL_TO", "").strip() or gmail_user

    email = EmailConfig(
        smtp_host=os.getenv("SMTP_HOST", "smtp.gmail.com").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "465")),
        username=gmail_user,
        password=gmail_pass,
        to_addr=gmail_to,
    )

    return AppConfig(
        primary_llm=primary,
        fallback_llm=fallback,
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        email=email,
    )
