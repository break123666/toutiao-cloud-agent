from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

from .config import GitHubConfig

LABEL_COLORS: dict[str, str] = {
    "头条长文": "d93f0b",
    "AI微头条快讯": "0e8a16",
    "热点微头条": "0e8a16",
    "AI科技": "1d76db",
    "财经民生": "fbca04",
    "股市复盘": "b60205",
    "商业热点": "fbca04",
    "每日复盘": "0052cc",
    "本机Antigravity": "5319e7",
    "云端自动兜底": "006b75",
    "模型:Antigravity": "5319e7",
    "模型:DeepSeek": "006b75",
    "模型:豆包": "ff6f00",
    "模型:Gemini": "1d76db",
    "模型:Qwen": "0e8a16",
    "模型:GitHubModels": "24292f",
}


def infer_model_label(author_or_provider: str) -> str:
    """Map author/provider string to a clean model attribution label for cross-model A/B tracking."""
    low = (author_or_provider or "").lower()
    if "doubao" in low or "豆包" in low or "seed-" in low:
        return "模型:豆包"
    if "deepseek" in low:
        return "模型:DeepSeek"
    if "antigravity" in low or low.startswith("local"):
        return "模型:Antigravity"
    if "gemini" in low:
        return "模型:Gemini"
    if "qwen" in low:
        return "模型:Qwen"
    if "github-models" in low:
        return "模型:GitHubModels"
    return "模型:其他"


def sanitize_flash_body(body_text: str) -> str:
    """Strip banned redundant prefixes/tags like 'AI资讯' / '【AI快讯】' from flash posts."""
    cleaned = body_text.strip()
    cleaned = re.sub(r"^(?:【\s*(?:AI\s*快讯|AI\s*资讯|快讯)\s*】\s*)+", "", cleaned)
    cleaned = re.sub(r"#AI\s*资讯(?=\s|$)", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"AI\s*资讯", "AI动态", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = "\n".join(line.strip() if line.startswith("#") else line.rstrip() for line in cleaned.splitlines())
    return cleaned.strip()


def format_post_markdown(
    *,
    badge: str,
    title: str,
    alt_titles: list[str],
    body_markdown: str,
    source_urls: list[str],
    provider_label: str,
    slot_id: str,
) -> str:
    sections: list[str] = [f"> **{badge}** ｜ 槽位 `{slot_id}` ｜ 生成通道 `{provider_label}`"]

    if alt_titles:
        alt_lines = "\n".join(f"{i}. {t}" for i, t in enumerate(alt_titles, 1))
        sections.append(f"### 备选高点击标题\n\n{alt_lines}")

    sections.append(f"---\n\n# {title}\n\n{body_markdown}\n\n---")

    if source_urls:
        src_lines = "\n".join(f"- {u}" for u in source_urls)
        sections.append(f"### 参考信源\n\n{src_lines}")

    sections.append(
        "### 发头条前必查 3 件事（防降权 / 冲高点击）\n\n"
        "1. **必配图（绝不裸奔）**：微头条严禁纯文字发布，必配 **1–3 张**强冲击实拍或数据对比图；长文优先 **3 图横排**（品牌门头/股价峰谷图/大字账本图）。\n"
        "2. **控频防踩踏**：与上一篇发布间隔 **≥45 分钟**，严禁 1 小时内连续发多篇拖垮冷启动权重。\n"
        "3. **首小时点火**：发布后 10 分钟内作者本人发 1 条带立场的**置顶神评**破冰评论区。"
    )

    sections.append("*(发完今日头条后，直接点击下方 **Close issue** 即可归档为已发布)*")
    return "\n\n".join(sections) + "\n"


def _ensure_labels_via_api(cfg: GitHubConfig, labels: list[str]) -> None:
    if not cfg.token or not cfg.repository:
        return
    headers = {
        "Authorization": f"Bearer {cfg.token}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "application/json",
    }
    for label in labels:
        payload = json.dumps(
            {
                "name": label,
                "color": LABEL_COLORS.get(label, "cfd3d7"),
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.github.com/repos/{cfg.repository}/labels",
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            urllib.request.urlopen(req, timeout=10).close()
        except urllib.error.HTTPError:
            # 422 already exists or permission limited -> safe to ignore
            pass
        except Exception:
            pass


def create_github_issue(
    cfg: GitHubConfig,
    *,
    issue_title: str,
    issue_body: str,
    labels: list[str],
    repo_dir: Path | None = None,
) -> str:
    """Publish formatted article as a GitHub Issue via REST API (Actions) or gh CLI (local Mac)."""
    if cfg.token and cfg.repository:
        _ensure_labels_via_api(cfg, labels)
        url = f"https://api.github.com/repos/{cfg.repository}/issues"
        payload = json.dumps(
            {
                "title": issue_title,
                "body": issue_body,
                "labels": labels,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {cfg.token}",
                "Accept": "application/vnd.github+json",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
        return str(data.get("html_url", ""))

    # Local fallback using already-authenticated `gh` CLI
    gh_bin = shutil.which("gh") or "/Users/machengqiang/.local/bin/gh"
    for label in labels:
        subprocess.run(
            [gh_bin, "label", "create", label, "--color", LABEL_COLORS.get(label, "cfd3d7"), "--force"],
            cwd=repo_dir,
            capture_output=True,
            text=True,
        )

    cmd = [gh_bin, "issue", "create", "--title", issue_title, "--body", issue_body]
    for label in labels:
        cmd.extend(["--label", label])
    proc = subprocess.run(cmd, cwd=repo_dir, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"gh issue create failed: {proc.stderr.strip()}")
    return proc.stdout.strip().splitlines()[-1].strip()
