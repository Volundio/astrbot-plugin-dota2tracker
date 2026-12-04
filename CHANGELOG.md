# Changelog

## [1.1.3] - 2026-12-04

业务代码审查后的缺陷修复与稳定性改进。

### 修复

- 战报推送：自动追踪遇到空或异常比赛记录时仅跳过单场，不再中断整轮扫描；同一会话使用相同模板重复发送 `-p` 等待解析时合并订阅，不再重复推送。
- 段位播报：掉出冠绝一世排行榜时整活播报正确判定为悲报；普通文本段位播报在冠绝排名变动时显示具体排名而非 `0`。
- 日报：日报、周报与群友名册跳过上游返回的空玩家或空扩展记录，单条异常数据不再导致整份报告失败；时间戳转换统一使用系统时区。
- 定时任务：启动时锚定初始时间窗口，避免刚过去的整点任务被立即补发，并兼容 NTP 亚秒级时钟回拨。
- 指令：纯符号或表情的物品搜索不再误匹配全部物品；参数解析支持带引号的 `-选项=值` 与 `--` 结束符；超大数字格式化不再因精度上限报错；私聊空群号与不支持平台的事件拦截处理更稳健。
- 平台：多机器人账号接入同一 OneBot 适配器时，提示撤回、群成员列表和群名片/头像查询按对应账号路由。
- 配置：校验 API Token/Key 请求头字符与代理端口范围，拒绝布尔值或小数作为整数配置；日志脱敏覆盖转义序列、代理密码与认证请求头。
- 网络：Stratz 列表与英雄统计接口增加响应结构校验；并发拉取补丁说明时复用同一请求；卸载取消与纯网络拉取失败降为调试日志。
- 存储：数据库查询、写入与关闭统一加锁串行化，迁移失败时自动关闭连接并复位状态。
- 生命周期：插件启动与卸载增加并发锁与关闭保护，防止卸载期间产生残留后台任务。
- 图片：无熊德鲁伊战报补齐 6 个空熊灵物品格以保持表格对齐；日报头像地址转义特殊字符；修复模板多字节转义解析与常量参数 HTML 转义。
- WebUI：订阅页正确显示段位星级与冠绝排名，导入完成后保留结果提示，后台修改订阅/解绑/导入后同步刷新成员缓存，并补全提示横幅样式、模板分类翻译及上传句柄清理。

### Fixed

- Match reports: Null or malformed match entries during tracking only skip the affected match instead of aborting the scan; duplicate `-p` waits from the same chat and template are merged without sending twice.
- Rank broadcasts: Dropping off the Immortal leaderboard is reported as a demotion instead of a promotion in fun broadcasts; plain-text rank broadcasts show the Immortal leaderboard rank instead of `0`.
- Daily report: Daily/weekly reports and member rosters skip null player or extension entries instead of failing the whole report; timestamp conversion consistently uses the system time zone.
- Scheduler: Anchors the initial tick window at startup so recently passed report hours are not immediately re-triggered, and tolerates sub-second backward NTP clock slews.
- Commands: Punctuation-only or emoji item searches no longer match every item; argument parsing supports quoted `-opt=value` flags and `--`; formatting huge numbers no longer hits precision errors; empty group IDs and unsupported-platform refusals are handled cleanly.
- Platforms: With multiple bots connected to OneBot, tip recall, member filtering and group card/avatar lookups route through the matching bot account.
- Config: Validates header-safe characters for API tokens/keys and proxy port ranges, rejects booleans and non-integer floats for integer options, and redacts escaped secrets, proxy passwords and auth headers in logs.
- Network: Validates Stratz list and hero-stats response shapes, shares in-flight patch-notes requests across concurrent callers, and logs unload cancellations and all-network fetch failures at debug level.
- Storage: Serializes database reads, writes and close operations under a single lock, and cleans up the connection if schema migration fails.
- Lifecycle: Guards plugin startup and shutdown against concurrent initialization and prevents late background tasks from spawning during unload.
- Images: Preserves 6 empty spirit-bear item slots for bearless Lone Druid to keep match-table alignment, escapes special characters in daily-report avatar URLs, and fixes UTF-8 template string unescaping and HTML parameter escaping.
- WebUI: Displays stored medal stars and Immortal ranks in subscriptions, keeps the result banner visible after import, syncs the member cache after subscription/unbind/import changes, and completes info-banner styles, template-kind translations and upload handle cleanup.

**Full Changelog**: https://github.com/Volundio/astrbot-plugin-dota2tracker/compare/v1.1.2...v1.1.3

## [1.1.2] - 2026-10-28

修复低优先级问题，并新增自动发布流程。

### 新增

- 发布：版本号变化时由 GitHub Actions 自动校验、测试、打包插件 zip 并发布 Release，Release 中的 zip 可在 WebUI“从文件安装”。

### 修复

- 定时任务：日报和周报每天最多触发一次，系统时钟回拨或夏令时重复的一小时不再重复发送，时钟前跳或任务卡顿时会补发。
- 定时任务：日期计算使用系统时区规则，夏令时切换当天的日报区间不再偏移一小时。
- 战报推送：用 `-p` 先加入等待的比赛，群里仍会收到自动播报，且不会重复。
- 战报推送：OpenDota 解析请求和等待日志按时间间隔触发，不再因等待中的比赛数量而永远不触发。
- 网络：每个请求受 15 秒总时限约束，缓慢的响应不再长时间占用请求队列。
- 存储：过期缓存每小时清理一次，长期运行时数据库不再持续增长。
- 生命周期：成员缓存刷新任务在卸载插件时会被取消；插件在没有平台时重载，首个平台加载后即开始追踪。
- 指令：非 OneBot 平台上提示消息发送失败时不再导致指令失败；私聊不再可能匹配到号码相同的群的绑定。
- 指令：开启 AstrBot 文本转图片时，插件的回复和图片不会被替换。
- 图片：Stratz 返回空的玩家账号数据时玩家图可以正常生成；整活段位播报的布局不再受昵称内容影响。
- WebUI：清除缓存不再能重置 OpenDota 每日调用计数；超大导入文件在写入磁盘前即被拒绝；插件停用后移除接口，卸载期间的请求返回“插件未运行”。

### Added

- Release: When the version changes, GitHub Actions validates, tests and packages the plugin zip and publishes a release; the zip can be installed in the WebUI via "Install from File".

### Fixed

- Scheduler: Daily and weekly reports fire at most once per day; a clock stepping back or the repeated DST hour no longer sends them twice, and a clock jump forward or a stalled loop catches them up.
- Scheduler: Dates use the system time zone rules, so the daily report window no longer shifts by an hour on DST change days.
- Match reports: A match queued first with `-p` still gets the automatic group broadcast, without duplicates.
- Match reports: OpenDota parse requests and waiting logs are time based and no longer depend on how many matches are waiting.
- Network: Every request has a 15-second overall deadline, so slow responses no longer hold the request queue.
- Storage: Expired cache rows are purged hourly instead of only at startup.
- Lifecycle: Member cache refresh tasks are cancelled on unload; a plugin reloaded without any platform starts tracking when the first platform loads.
- Commands: A failed tip message on non-OneBot platforms no longer fails the command; private chats can no longer match the bindings of a group with the same number.
- Commands: With AstrBot's text-to-image enabled, the plugin's replies and images are no longer replaced.
- Images: Player images render when Stratz returns an empty steam account; nicknames can no longer rearrange the fun rank broadcast.
- WebUI: Clearing caches can no longer reset the OpenDota daily counter; oversized import files are rejected before being written to disk; routes are removed when the plugin is disabled and requests during unload answer "plugin not running".

**Full Changelog**: https://github.com/Volundio/astrbot-plugin-dota2tracker/compare/v1.1.1...v1.1.2

## [1.1.1] - 2026-10-27

全量代码审查后的缺陷修复。

### 修复

- 战报推送：渲染或格式化失败时不再把比赛标记为已发送，改为保留并在下一轮重试（最多 3 轮）。
- 战报推送：发布期间通过 `-p` 加入的订阅者不再丢失；发布中途重载插件后只补发尚未发送的目标，不再重复推送。
- 战报推送：超过解析超时 24 小时仍无数据的比赛自动放弃，不再无限占用轮询和 OpenDota 配额。
- 日报：当天比赛 MVP 分全为负时不再导致所有群的日报发送失败；单个群的数据异常不再影响其他群，周报同理。
- 日报：统计区间限定为前一自然日，凌晨的比赛不再被计入两份日报。
- 配置：代理地址格式无效时提示错误并忽略代理，不再导致插件无法加载。
- 存储：数据库事务在开始阶段被取消时正确回滚，不再导致后续写入失败。
- 指令：在 AstrBot 中重命名指令或修改别名后，参数解析保持正确。
- 指令：恢复 `-h` / `--help` 指令帮助，新增根指令 `dota2tracker` 列出全部子指令。
- 指令：内部错误不再把原始异常文本回复到聊天中。
- 图片：昵称或 Steam 名中伪造的图片占位符不再被替换为图片数据。
- WebUI：导入改为先整体校验、再单事务写入；无效 SteamID 和缺少 UMO 的记录被忽略并计数，未订阅的频道也能正确恢复。

### 移除

- 指令：移除 `/dota2tracker <子指令>` 指令组写法（只给其中一种写法设置权限时，另一种仍对所有人开放），请使用中文别名或 `dota2tracker.<子指令>`。

### Fixed

- Match reports: A render or formatting failure no longer marks the match as sent; it stays pending and is retried on the next round (up to 3 rounds).
- Match reports: Subscribers added with `-p` while a report is being published are no longer lost; after a reload mid-publication only the remaining destinations are sent, without duplicates.
- Match reports: Matches that still have no data 24 hours after the parse timeout are dropped instead of being polled forever and using OpenDota quota.
- Daily report: A day where every MVP score is negative no longer stops the reports of all channels; a channel with inconsistent data no longer affects the others, and the same applies to the weekly report.
- Daily report: The report covers exactly the previous calendar day, so early-morning matches are no longer counted in two reports.
- Config: An invalid proxy address is reported and ignored instead of preventing the plugin from loading.
- Storage: A database transaction cancelled while starting is rolled back and no longer breaks later writes.
- Commands: Arguments are still parsed correctly after a command is renamed or re-aliased in AstrBot.
- Commands: Restored `-h` / `--help` command help and added the root command `dota2tracker` listing all subcommands.
- Commands: Internal errors no longer send raw exception text to the chat.
- Images: Fake image placeholders in nicknames or Steam names are no longer replaced with image data.
- WebUI: Import validates the whole file first and writes in a single transaction; invalid SteamIDs and rows without a UMO are ignored and counted, and unsubscribed channels are restored correctly.

### Removed

- Commands: Removed the `/dota2tracker <subcommand>` command-group form (a permission set on one form left the other open to everyone); use the Chinese aliases or `dota2tracker.<subcommand>`.

**Full Changelog**: https://github.com/Volundio/astrbot-plugin-dota2tracker/compare/v1.1.0...v1.1.1

## [1.1.0] - 2026-10-27

移除字体配置，图片改用渲染机系统默认字体。

### 移除

- 字体：删除字体目录扫描、监听与子集化内嵌，模板使用渲染服务所在机器的系统默认字体。
- 配置：移除 `font_path`、`fonts`（sans/serif/mono）和 `font_embed_max_kb` 配置项。
- WebUI：移除 `fonts/rescan` 接口和模板视图中的字体卡片，改为显示渲染统计。
- 依赖：移除 `fonttools` 与 `watchfiles`。

### Removed

- Fonts: Removed font directory scanning, watching and subset embedding; templates use the default system fonts of the t2i renderer machine.
- Config: Removed the `font_path`, `fonts` (sans/serif/mono) and `font_embed_max_kb` options.
- WebUI: Removed the `fonts/rescan` API and the fonts card in the templates view; it now shows render statistics.
- Dependencies: Dropped `fonttools` and `watchfiles`.

**Full Changelog**: https://github.com/Volundio/astrbot-plugin-dota2tracker/commits/v1.1.0

## [1.0.0] - 2026-10-27

从 koishi-plugin-dota2tracker 移植到 AstrBot 的首个版本。

### 新增

- 指令：订阅/取消订阅、绑定/解绑/改名、群友名册、比赛/最近比赛/玩家/英雄/物品查询、今日英雄和帮助，共 13 条，支持中文别名。
- 追踪：Stratz 比赛自动追踪、请求解析与超时发布，可选 OpenDota 回退及每日调用计数。
- 播报：图文战报、段位星级/冠绝变动播报（普通与整活模板）、日报与周报。
- 模板：全部 13 个原有图片模板改写为 Jinja2，支持中英文。
- 平台：QQ OneBot v11 为主要平台（提示撤回、离群过滤、群名片/头像）；Telegram、Discord 等平台通用兼容。
- WebUI：概览、订阅、模板、诊断四个可视化视图，支持订阅数据导出/导入备份。
- 存储：SQLite 持久化订阅、绑定、段位、比赛扩展与待解析比赛，重载后自动恢复。

### Added

- Commands: 13 commands (subscribe/unsubscribe, bind/unbind/rename, members, match/recent match/player/hero/item lookup, hero of the day, help) with Chinese aliases.
- Tracking: Automatic Stratz match tracking, parse requests and timed publishing, with optional OpenDota fallback and daily call counter.
- Broadcasts: Image match reports, rank star/leaderboard change broadcasts (normal and fun templates), daily and weekly reports.
- Templates: All 13 original image templates ported to Jinja2, in Chinese and English.
- Platforms: QQ OneBot v11 as the primary platform (tip recall, member filtering, group cards/avatars); best-effort support for Telegram, Discord and others.
- WebUI: Overview, subscriptions, templates and diagnostics views, with export/import backups.
- Storage: SQLite for subscriptions, bindings, ranks, match extensions and pending matches, restored after reload.
