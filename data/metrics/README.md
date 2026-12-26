# 复盘成绩关联表说明（`data/metrics/YYYY-MM.csv`）

本目录按月保存每一篇文章与今日头条后台真实表现数据的关联账本。

## 协作分工
- **写稿流水线（本机 + 云端）**：每发布 1 篇新稿，自动在对应月份 CSV 中追加一行元数据（`issue_number` 至 `issue_url`），**右侧成绩列一律留空**；若同一篇文章后续改稿同步元数据，代码**严禁覆盖**右侧已回填的成绩数据。
- **Muse / 主控台复盘**：**每小时**从今日头条后台读取各篇最新真实数据，按 `issue_number`（或 `title` / `output_file`）匹配并回填右侧成绩列；每次推送 `data/metrics/YYYY-MM.csv` 到 GitHub `main` 分支后，云端 `Hourly Muse Viral Sync & Sprint Booster` 会在几秒内自动重算 `data/sprint_status.json`（同时每小时 `:05` 定时兜底巡检），实现小时级实时联动。

## 字段定义
| 列名 | 维护方 | 说明 |
|---|---|---|
| `issue_number` | 系统自动 | GitHub Issue 编号（如 `37`），唯一主键 |
| `date` | 系统自动 | 生成日期（北京时间 `YYYY-MM-DD`） |
| `slot_id` | 系统自动 | 槽位 ID（如 `2026-12-26:flash:09`） |
| `mode` | 系统自动 | `long`（深度长文） / `flash`（微头条） |
| `track` | 系统自动 | `hot`（财经民生热点） / `ai`（大众科技） |
| `author` | 系统自动 | `local-antigravity` / `cloud/...` |
| `title` | 系统自动 | 文章主标题 |
| `structure_type` | Muse/复盘 | 内容结构标签（如 `账本测算`/`政策拆解`/`产业链对照`/`法律红线`/`反差短评`） |
| `output_file` | 系统自动 | 仓库内原文相对路径（`posts/YYYY-MM/YYYY-MM-DD/...md`） |
| `issue_url` | 系统自动 | GitHub Issue 链接 |
| `published_to_toutiao` | Muse | 是否已发布到今日头条（`yes` / `no`） |
| `impressions` | Muse | 展现量 |
| `reads` | Muse | 阅读量 |
| `ctr` | Muse | 点击率（如 `12.4%`） |
| `likes` | Muse | 点赞数 |
| `comments` | Muse | 评论数 |
| `favorites` | Muse | 收藏数 |
| `shares` | Muse | 转发数 |
| `review_notes` | Muse/复盘 | 爆款/扑街原因一句话复盘 |
| `updated_by` | Muse | 最近更新来源与时间（如 `muse:2026-12-27`） |
