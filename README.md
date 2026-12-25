# 头条云端自动写稿 Agent（魔搭免费 DeepSeek → Gmail 推送）

零服务器费用、电脑关机也能 24 小时云端自动运行：
- **每天 5 篇爆款长文**（北京时间 `08:00 / 11:00 / 14:00 / 18:00 / 21:00`）：3 篇 AI/科技前沿 + 2 篇商业/汽车/国际热点，每篇带主标题 + 3 个备选高点击标题 + 2000–2600 字正文 + 附件 `.md`。
- **每 2 小时 1 条实时 AI 微头条短讯**（北京时间 `08:20–22:20` 共 8 条）：320–550 字高互动快讯 + 话题标签。
- **自动去重**：已写选题自动记录到 `data/ledger.json`，不会撞车。
- **直推 Gmail**：手机 Gmail App 秒收排版清晰的图文邮件 + `.md` 附件，点开直接全选复制发今日头条，零截断、零头条风控。

---

## 5 分钟部署清单

### 第 1 步：拿 2 个免费密钥
1. **魔搭社区 API Token（`LLM_API_KEY`）**
   - 打开 https://modelscope.cn/my/settings/token ，复制你的 `default` 访问令牌。
   - 默认调用免费模型：`deepseek-ai/DeepSeek-V4.1-Flash-1214:auto`（接口 `https://api-inference.modelscope.cn/v1`）。
2. **Gmail 16 位应用专用密码（`GMAIL_APP_PASSWORD`）**
   - 登录 Google 账号 → 安全性（https://myaccount.google.com/security）→ 确保已开启**两步验证（2-Step Verification）**。
   - 打开 https://myaccount.google.com/apppasswords → 名称随便填 `ToutiaoAgent` → 点创建 → 复制生成的 **16 位字母密码**（不是你的 Gmail 登录密码）。

### 第 2 步：推到你的 GitHub 私有仓库
1. 在 GitHub 新建一个 **Private（私有）** 仓库（例如 `toutiao-cloud-agent`）。
2. 在本目录执行：
   ```bash
   git init -b main
   git add .
   git commit -m "init toutiao cloud agent"
   git remote add origin https://github.com/<你的用户名>/toutiao-cloud-agent.git
   git push -u origin main
   ```

### 第 3 步：在 GitHub 填入 3 个必填 Secrets
打开仓库 → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**，依次添加：

| Secret 名称 | 必填 | 填什么 |
|---|---|---|
| `LLM_API_KEY` | ✅ 必填 | 魔搭访问令牌（`ms-...`） |
| `GMAIL_USER` | ✅ 必填 | 你的发件 Gmail 地址（如 `xxx@gmail.com`） |
| `GMAIL_APP_PASSWORD` | ✅ 必填 | 第 1 步拿到的 16 位 Gmail 应用专用密码 |
| `GMAIL_TO` | 可选 | 收件邮箱（不填默认发给 `GMAIL_USER` 自己） |
| `FALLBACK_LLM_BASE_URL` | 可选 | 备用模型接口（如 Nvidia NIM `https://integrate.api.nvidia.com/v1`） |
| `FALLBACK_LLM_API_KEY` | 可选 | 备用模型 API Key（防魔搭魔粒未登录过期断供） |
| `FALLBACK_LLM_MODEL` | 可选 | 备用模型 ID |
| `TAVILY_API_KEY` | 可选 | Tavily 免费搜索 Key（不填也照常跑内置多源 RSS） |

### 第 4 步：立即手动测试 1 次
1. 打开仓库顶部 **Actions** 标签页。
2. 点左侧 **Realtime AI Flash News** 或 **Daily 5 Toutiao Long Articles** → 点右上角 **Run workflow**。
3. 30 秒后检查你的 Gmail 收件箱！

---

## 本地调试命令

```bash
cp .env.example .env
# 编辑 .env 填入你的密钥后（零第三方依赖，无需 pip install）：

# 仅试跑写稿不发邮件
python3 -m src.main --mode flash --dry-run
python3 -m src.main --mode long --track ai --dry-run

# 真实发一封测试邮件到 Gmail
python3 -m src.main --mode flash
```

## 魔搭魔粒防过期提示
魔搭每日免费魔粒为“每日登录领取、24 小时有效”。如果连续多天不登录魔搭网页导致魔粒过期，建议在 GitHub Secrets 里顺手配置 `FALLBACK_LLM_*`（如免费的 Nvidia NIM `https://integrate.api.nvidia.com/v1`），主通道失败时脚本会自动无缝切换备用通道，确保全年不断更。
