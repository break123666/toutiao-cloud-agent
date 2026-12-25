# 头条双引擎自动写稿 Agent（电脑开机 Antigravity 优先写 + 关机云端 DeepSeek 自动顶上 → 直推 Gmail）

零服务器费用、零第三方依赖、双端共享去重槽位，**绝不漏发、绝不重复发两封邮件**：

## 工作原理（双引擎无缝接力）

| 场景 | 谁来写？ | 触发时间（北京时间） | 协同机制 |
|---|---|---|---|
| **电脑开机在线** | **本机 Antigravity（优先）** | 长文：`08:00 / 11:00 / 14:00 / 18:00 / 21:00`<br>AI短讯：`08:20–22:20` 每2小时 | 写完直接发 Gmail，同时把当前槽位 `slot_id` 写入 `data/ledger.json` 并推送到 GitHub |
| **电脑关机/合盖/出门** | **云端 GitHub Actions + 魔搭免费 DeepSeek（自动兜底）** | 长文：`08:15 / 11:15 / 14:15 / 18:15 / 21:15`<br>AI短讯：`08:35–22:35` 每2小时 | 晚 15 分钟检查 `data/ledger.json`：若本机已占槽则**直接跳过**；若槽位空着则**自动拉取原文正文 + 同话题多源交叉报道**，由 DeepSeek 写稿直推 Gmail |

---

## 5 分钟配置上线（两端共用 Gmail）

### 第 1 步：拿 2 个免费密钥
1. **魔搭社区 API Token（`LLM_API_KEY`）**
   - 打开 https://modelscope.cn/my/settings/token ，复制你的 `default` 访问令牌。
   - 默认调用免费模型：`deepseek-ai/DeepSeek-V4.1-Flash-1214:auto`（`https://api-inference.modelscope.cn/v1`）。
2. **Gmail 16 位应用专用密码（`GMAIL_APP_PASSWORD`）**
   - 确保 Google 账号已开启两步验证（https://myaccount.google.com/security）。
   - 打开 https://myaccount.google.com/apppasswords → 名称填 `ToutiaoAgent` → 创建并复制 16 位应用专用密码。

### 第 2 步：在 GitHub 仓库填 3 个必填 Secrets（供云端 DeepSeek 兜底）
打开仓库 → **Settings → Secrets and variables → Actions → New repository secret**：
- `LLM_API_KEY`：魔搭访问令牌（`ms-...`）
- `GMAIL_USER`：你的发件 Gmail 地址
- `GMAIL_APP_PASSWORD`：16 位 Gmail 应用专用密码
- *(可选)* `GMAIL_TO`（默认发给自己）、`FALLBACK_LLM_*`（备用模型防魔搭魔粒过期）、`TAVILY_API_KEY`（免费搜索增强）

### 第 3 步：在本机配一份 `.env`（供电脑开机时 Antigravity 直接发 Gmail）
```bash
cp .env.example .env
# 在本机 .env 里填上 GMAIL_USER 和 GMAIL_APP_PASSWORD 即可（.env 已被 .gitignore 忽略，绝不会推到 GitHub！）
```

### 第 4 步：立即测试
- **测云端**：进 GitHub 仓库 **Actions** → 点任意 workflow → **Run workflow**，30 秒收邮件！
- **测本机**：
  ```bash
  python3 -m unittest discover -s tests -v
  python3 -m src.main --mode long --track ai --dry-run
  ```
