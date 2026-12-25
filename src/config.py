from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
PROMPTS_DIR = ROOT_DIR / "prompts"
POSTS_DIR = ROOT_DIR / "posts"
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
class GitHubConfig:
    token: str
    repository: str


@dataclass(frozen=True)
class AppConfig:
    providers: list[LLMProvider]
    tavily_api_key: str
    github: GitHubConfig


def load_config() -> AppConfig:
    _load_dotenv_if_present()

    providers: list[LLMProvider] = []

    # 1. Primary: ModelScope (if LLM_API_KEY is set)
    primary_key = os.getenv("LLM_API_KEY", "").strip()
    if primary_key:
        providers.append(
            LLMProvider(
                name="modelscope",
                base_url=os.getenv("LLM_BASE_URL", "https://api-inference.modelscope.cn/v1").rstrip("/"),
                api_key=primary_key,
                model=os.getenv("LLM_MODEL", "deepseek-ai/DeepSeek-V4.1-Flash-1214:auto").strip(),
            )
        )

    # 2. Optional custom fallback
    fb_url = os.getenv("FALLBACK_LLM_BASE_URL", "").strip().rstrip("/")
    fb_key = os.getenv("FALLBACK_LLM_API_KEY", "").strip()
    fb_model = os.getenv("FALLBACK_LLM_MODEL", "").strip()
    if fb_url and fb_key and fb_model:
        providers.append(LLMProvider(name="fallback", base_url=fb_url, api_key=fb_key, model=fb_model))

    # 3. Zero-config GitHub Models fallback (uses built-in GITHUB_TOKEN)
    gh_token = os.getenv("GITHUB_TOKEN", "").strip()
    gh_models_url = os.getenv("GITHUB_MODELS_URL", "https://models.github.ai/inference").rstrip("/")
    gh_models_raw = os.getenv(
        "GITHUB_MODELS_LIST",
        "deepseek/deepseek-v3-0324,deepseek/deepseek-r1,openai/gpt-4o-mini",
    )
    if gh_token:
        for model_id in [m.strip() for m in gh_models_raw.split(",") if m.strip()]:
            providers.append(
                LLMProvider(
                    name="github-models",
                    base_url=gh_models_url,
                    api_key=gh_token,
                    model=model_id,
                )
            )

    gh_repo = os.getenv("GITHUB_REPOSITORY", "break123666/toutiao-cloud-agent").strip()

    return AppConfig(
        providers=providers,
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        github=GitHubConfig(token=gh_token, repository=gh_repo),
    )
