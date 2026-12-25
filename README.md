# 头条双引擎自动写稿 Agent（全程 GitHub 原生交付｜0 邮箱配置｜0 服务器费用）

不要 Gmail、不要企业微信、不要任何服务器，**100% 跑在 GitHub 上**：

- **电脑开机时**：由本机 **Antigravity** 优先深度调研、按爆款写作规范成稿 → 自动在仓库开一条带标签的 **GitHub Issue** + 归档到 `posts/YYYY-MM-DD/` + 推送槽位占坑。
- **电脑关机/合盖/出门时**：晚 15 分钟由 **GitHub Actions** 自动接棒 → 自动抓原文正文 + 同话题交叉报道 → 优先调用**魔搭免费 DeepSeek**（若未填 Token 或魔粒过期，自动无缝切换 **GitHub Models 免费通道**）→ 同样直接发成 **GitHub Issue** + 归档到 `posts/`。

---

## 怎么看稿和发头条（最爽的工作流）

1. 手机装一个 **GitHub App**（登录你的 `break123666` 账号），打开本仓库的 **Issues** 通知，每出一篇稿手机实时弹提醒。
2. 点开 Issue → 全文和 3 个备选高点击标题排得干干净净，直接复制发今日头条。
3. 发完头条顺手点一下 **Close issue**，天然变成你的「待发 / 已发」稿件看板！
4. 所有历史成稿也同时永久归档在 `posts/YYYY-MM-DD/` 目录里（Muse 也能直接读这个公开仓库）。

---

## 定时计划（北京时间 UTC+8）

| 类型 | 本机 Antigravity 优先 | 云端 GitHub Actions 自动兜底 | 内容分工 |
|---|---|---|---|
| **每日 5 篇长文** | `08:00 / 11:00 / 14:00 / 18:00 / 21:00` | `08:15 / 11:15 / 14:15 / 18:15 / 21:15` | 08/11/18 点写 **财经民生与商业大事件（3 篇主力）**；14/21 点写 **大众可感知 AI 科技（2 篇，禁纯技术/ToB水稿）** |
| **每 2 小时 AI 快讯** | `08:20–22:20` 每 2 小时 | `08:35–22:35` 每 2 小时 | 320–500 字高信息密度微头条（只选大众秒懂硬新闻，宁短勿水） |

---

## 只需 1 个 Secret 即可上线（全程 0 邮箱、0 服务器）

1. **本机 Antigravity 优先写**：已自动复用本机 `gh` 登录态，**无需填任何密钥**，直接发 GitHub Issue + 推仓库。
2. **云端 GitHub Actions 兜底写**：只需在仓库 `Settings → Secrets and variables → Actions → New repository secret` 填 **1 个 Secret**：
   - `LLM_API_KEY`：填入你的魔搭社区访问令牌（`ms-...`），调用免费模型 `deepseek-ai/DeepSeek-V4.1-Flash-1214:auto`。
   - *(可选)* `FALLBACK_LLM_BASE_URL` / `FALLBACK_LLM_API_KEY` / `FALLBACK_LLM_MODEL`：可再配一个备用通道（如 Nvidia NIM），防止魔搭魔粒未登录过期。
   - *(可选)* `TAVILY_API_KEY`：Tavily 每月 1000 次免费搜索增强。
