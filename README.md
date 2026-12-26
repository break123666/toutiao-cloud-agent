# 头条双引擎自动写稿 Agent（全程 GitHub 原生交付｜0 邮箱配置｜0 服务器费用）

不要 Gmail、不要企业微信、不要任何服务器，**100% 跑在 GitHub 上**：

- **电脑开机时**：由本机 **Antigravity** 优先深度调研、按爆款写作规范成稿 → 自动在仓库开一条带标签的 **GitHub Issue** + 归档到 `posts/YYYY-MM-DD/` + 推送槽位占坑。
- **电脑关机/合盖/出门时**：晚 15 分钟由 **GitHub Actions** 自动接棒 → 自动抓原文正文 + 同话题交叉报道 → 优先调用**魔搭免费 DeepSeek**（若未填 Token 或魔粒过期，自动无缝切换 **GitHub Models 免费通道**）→ 同样直接发成 **GitHub Issue** + 归档到 `posts/`。

---

## 怎么看稿和发头条（最爽的工作流）

1. 手机装一个 **GitHub App**（登录你的 `break123666` 账号），打开本仓库的 **Issues** 通知，每出一篇稿手机实时弹提醒。
2. 点开 Issue → 全文和 3 个备选高点击标题排得干干净净，直接复制发今日头条。
3. 发完头条顺手点一下 **Close issue**，天然变成你的「待发 / 已发」稿件看板！
4. 所有历史成稿按月永久归档在 `posts/YYYY-MM/YYYY-MM-DD/`（全量索引存 `data/archive/YYYY-MM.jsonl`，复盘成绩关联表存 `data/metrics/YYYY-MM.csv`，Muse 可直接读取与回填阅读/互动数据）。

---

## 定时计划（北京时间 UTC+8，每日 40 篇，全天硬上限 50 篇）

| 类型 | 本机 Antigravity 优先 | 云端 GitHub Actions 自动兜底 | 内容分工 |
|---|---|---|---|
| **每日 24 篇长文** | `09:00–20:30` 每半小时 1 篇（单对话日清复用） | `09:15–20:45` 每半小时 1 篇 | **财经民生与商业大事件 16 篇** + **股市大牛股跌落神坛复盘 4 篇**（09:30/11:30/15:00/19:30）+ **大众可感知 AI 科技 4 篇**（10:00/14:00/16:00/20:00） |
| **每日 16 篇热点微头条** | `07:20–22:20` 每小时 `:20`（单对话日清复用） | `07:35–22:35` 每小时 `:35` | **全网热点/民生高互动短评 12 篇** + **股市强反差微头条 2 篇**（09:20/15:20）+ **大众科技微头条 2 篇**（10:20/20:20；禁写“AI资讯”标签与栏目头） |

---

## 只需 1 个 Secret 即可上线（全程 0 邮箱、0 服务器）

1. **本机 Antigravity 优先写**：已自动复用本机 `gh` 登录态，**无需填任何密钥**，直接发 GitHub Issue + 推仓库。
2. **云端 GitHub Actions 兜底写**：只需在仓库 `Settings → Secrets and variables → Actions → New repository secret` 填 **1 个 Secret**：
   - `LLM_API_KEY`：填入你的魔搭社区访问令牌（`ms-...`），调用免费模型 `deepseek-ai/DeepSeek-V4.1-Flash-1214:auto`。
   - *(可选)* `FALLBACK_LLM_BASE_URL` / `FALLBACK_LLM_API_KEY` / `FALLBACK_LLM_MODEL`：可再配一个备用通道（如 Nvidia NIM），防止魔搭魔粒未登录过期。
   - *(可选)* `TAVILY_API_KEY`：Tavily 每月 1000 次免费搜索增强。
