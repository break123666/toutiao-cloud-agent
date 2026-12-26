from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
ARCHIVE_DIR = DATA_DIR / "archive"
METRICS_DIR = DATA_DIR / "metrics"
ITERATION_LOG_DIR = DATA_DIR / "iteration_log"
PROMPTS_DIR = ROOT_DIR / "prompts"
POSTS_DIR = ROOT_DIR / "posts"
LEDGER_PATH = DATA_DIR / "ledger.json"
PLAYBOOK_PATH = DATA_DIR / "viral_playbook.md"
SPRINT_STATUS_PATH = DATA_DIR / "sprint_status.json"
FINANCE_BANK_PATH = DATA_DIR / "finance_topic_bank.json"
RESEARCH_DIR = DATA_DIR / "research"
RESEARCH_ACCOUNTS_PATH = RESEARCH_DIR / "accounts.json"
RESEARCH_CASES_PATH = RESEARCH_DIR / "cases.json"
RESEARCH_DIRECTIONS_PATH = RESEARCH_DIR / "directions.json"
RESEARCH_EVENTS_PATH = RESEARCH_DIR / "events.json"

DEFAULT_MODELSCOPE_MODELS = (
    "deepseek-ai/DeepSeek-V4.1-Flash-1214:auto,"
    "deepseek-ai/DeepSeek-V4.1-Flash-1017:auto,"
    "deepseek-ai/DeepSeek-V4.1-Flash:auto,"
    "Qwen/Qwen3.5-122B-A10B,"
    "Qwen/Qwen3.5-35B-A3B,"
    "Qwen/Qwen2.5-72B-Instruct"
)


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

    # 1. Optional Top Free Tier: Google AI Studio Gemini (OpenAI-compatible endpoint, smarter & less robotic)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    if gemini_key:
        gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip()
        providers.append(
            LLMProvider(
                name="gemini",
                base_url="https://generativelanguage.googleapis.com/v1beta/openai",
                api_key=gemini_key,
                model=gemini_model,
            )
        )

    # 2. Optional Custom Primary/Fallback (e.g. Volcengine Ark / SiliconFlow / DeepSeek Official / OpenRouter)
    fb_url = os.getenv("FALLBACK_LLM_BASE_URL", "").strip().rstrip("/")
    fb_key = os.getenv("FALLBACK_LLM_API_KEY", "").strip()
    fb_model = os.getenv("FALLBACK_LLM_MODEL", "").strip()
    if fb_url and fb_key and fb_model:
        providers.append(LLMProvider(name="fallback", base_url=fb_url, api_key=fb_key, model=fb_model))

    # 3. ModelScope multi-model automatic failover chain (free daily quota)
    primary_key = os.getenv("LLM_API_KEY", "").strip()
    if primary_key:
        base_url = os.getenv("LLM_BASE_URL", "https://api-inference.modelscope.cn/v1").rstrip("/")
        primary_model = os.getenv("LLM_MODEL", "").strip()
        fallback_list = os.getenv("LLM_MODELS_FALLBACK", DEFAULT_MODELSCOPE_MODELS)
        model_chain: list[str] = []
        for candidate in ([primary_model] if primary_model else []) + fallback_list.split(","):
            m = candidate.strip()
            if m and m not in model_chain:
                model_chain.append(m)
        for model_id in model_chain:
            providers.append(
                LLMProvider(
                    name="modelscope",
                    base_url=base_url,
                    api_key=primary_key,
                    model=model_id,
                )
            )

    # 4. Optional Permanent Free Fallback: Zhipu AI GLM-4-Flash (OpenAI-compatible)
    zhipu_key = os.getenv("ZHIPU_API_KEY", "").strip()
    if zhipu_key:
        zhipu_model = os.getenv("ZHIPU_MODEL", "glm-4-flash").strip()
        providers.append(
            LLMProvider(
                name="zhipu",
                base_url="https://open.bigmodel.cn/api/paas/v4",
                api_key=zhipu_key,
                model=zhipu_model,
            )
        )

    gh_token = os.getenv("GITHUB_TOKEN", "").strip()
    gh_repo = os.getenv("GITHUB_REPOSITORY", "break123666/toutiao-cloud-agent").strip()

    # 5. Built-in Zero-Config Free Fallback: GitHub Models (reuses GITHUB_TOKEN with models:read)
    if gh_token:
        for gh_model in ("deepseek/DeepSeek-V3-0324", "openai/gpt-4o-mini"):
            providers.append(
                LLMProvider(
                    name="github-models",
                    base_url="https://models.github.ai/inference",
                    api_key=gh_token,
                    model=gh_model,
                )
            )

    return AppConfig(
        providers=providers,
        tavily_api_key=os.getenv("TAVILY_API_KEY", "").strip(),
        github=GitHubConfig(token=gh_token, repository=gh_repo),
    )
