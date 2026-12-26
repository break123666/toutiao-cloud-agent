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

### 七天复盘
Muse 按 toutiao_content_id 关联平台作品，保留原 Issue。published_at、measured_at 使用带时区时间，published_title 填发布标题。缺失留空，后台真实零填 0。旧行未填发布时间时暂按稿件日期汇总。确认发布且阅读、展现、评论都回填后才能据此自动加量。单项达到阈值仍可提醒。手动冲刺单列。

../research 中 accounts 为待核对标账号，cases 为首批本号对照快照，events 为带来源的事件索引，directions 引用长期库 finance_topic_bank.json 的编号。仅作研究。原库 verified_facts 属候选材料，核对原文后填写 source_url、verified_at 并改 status 为 verified 才进入生产。复盘按同体裁、相同发布时长对比，记录每轮变更。受众锁定、连发降权、配图及置顶评论效果均待验证。低展现零阅读不足以淘汰方向，七天内每方向争取复测三至四轮。
