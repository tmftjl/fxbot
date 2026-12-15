# FxBot 控制台 API 契约（阶段 A）

## BotOps 输入区最终替换（2026-12-15）

输入区采用 gsuid `session-chat/Composer` 的普通/MD消息/Card/富媒体四页签、顶部模式提示、底部附件与右侧发送布局。普通及 MD 支持粘贴/选择图片；富媒体统一选择文件，按 MIME/扩展名分类；Enter 发送、Shift+Enter 换行，输入法组字时不发送。引用/@ 沿用消息右键入口与可移除标签；失败保留草稿，结果未知不自动重发。

`POST /fxbot/botops/send` 增加 mode（plain/markdown/card/rich，默认 plain）、markdown 字符串及 card 对象 `{type:'tuwen',content:{title?,description?,pic_url?,url?}}`。Card 至少一个非空字段，链接仅允许无凭证 HTTP(S)，正文与附件不混入 Card。MD 正文上限 32000 字符，卡片单字段上限 8000。图片最多 9 张/每张 32 MiB，视频 1 个/30 MiB、语音 1 个/10 MiB，普通文件仍为单个 30 MiB 且单独发送，按 Capability.FILE 开放。

适配器发送：QQ 将 Markdown 映射为原生 markdown，Card 映射为 ARK 24；所需平台权限、域名和消息发送限制由平台最终校验并回显错误。OneBot V11 不提供标准 Markdown，按正文文本发送；Card 编码为 JSON 图文卡片，是否支持由协议端决定，不自动换接口重发。QQ 多附件逐条提交，避免原有媒体字典覆盖同类附件；已经部分提交后出现错误按结果未知处理，不整条重试。

新历史段增加 markdown/content 和 card/content；HTTP/WS 共用序列化，卡片图片走受保护代理，列表预览、引用、复制与消息段展示均能保留正文。MD 展示使用 react-markdown/remark-gfm，不启用原始 HTML。Card 切换保留独立表单，发送成功清空草稿与附件；本次不引入 gsuid 虚拟会话或戳一戳协议。

## 消息看板最终替换（2026-12-15）

命令计数口径：通过权限与规则并进入处理函数才计数；普通命令/正则参与，on_message 只有声明非空筛选规则才参与，无规则全消息监听和 on_event 不参与。权限等级、群聊/私聊范围本身不算筛选规则。计数不等待发送成功，函数内部提前返回仍属于已调用。看板按当前声明过滤已有 route_result，排除转发消息、无规则复读等历史误计数；原始事件保留，不删除业务历史。

`/stats` 直接迁移 `temp/gsuid_hub/src/pages/Dashboard.tsx` 的数据块、月度小图、命令使用量、群组/个人命令堆叠图、近 60 天趋势、日期日历、范围/Bot 筛选和展开交互。旧 Stats 页面及其专用表格/排行面板已删除。中文文案直接内联，图表/日历组件保留来源署名；参考项目请求失败后生成随机指标的逻辑不迁移。

后端统一前缀 `/fxbot/stats/dashboard`，由 `runtime/dashboard.py` 读取真实统计：

| GET 路径 | 参数 | 响应 |
|---|---|---|
| `/bots` | 无 | `Array<{id,name}>`，包含 all 汇总、历史及在线 Bot |
| `/metrics` | bot_id=all | dau/dag/mau/mag、retention、newUsers/churnedUsers、dauMauRatio/dagMagRatio |
| `/commands` | bot_id=all | 最近 30 个自然日 `{date,sentCommands,receivedCommands,commandCalls,imageGenerated}[]` |
| `/users-groups` | bot_id=all | 最近 30 个自然日 `{date,users,groups}[]` |
| `/daily/commands` | date=YYYY-MM-DD、bot_id | `{command,count}[]` |
| `/daily/group-triggers` | date、bot_id | 每群一行，group 身份列加各命令计数 |
| `/daily/personal-triggers` | date、bot_id | 每用户一行，user 身份列加各命令计数 |
| `/daily/command-counts` | days=60（最大 90）、bot_id | `{date,count}[]` |

Bot 身份为后端转义生成的 platform:bot_id，不只使用裸 Bot ID。时间均按 Asia/Shanghai 自然日计算；月活是包含今天的近 30 天去重，留存是昨日用户今日再次活跃比例，流失是昨日活跃而今日未活跃人数。用户/群按 platform+user_id/target_id 去重，不简单相加跨群、跨 Bot 数字。

命令调用来自实际 route_result（排除 denied），显示名来自当前命令元数据；接收量来自 message_received，发送量来自成功 send；imageGenerated 按成功出站图片段数统计。新用户以 `dashboard_user_first_seen` 的首次观测为准，表随入站事件同事务维护，原始事件保留 90 天。旧统计未采集的用户/命令明细无法追溯重建；历史空缺不填随机数，不把今日零值替换为前几日非零值。页面请求失败显示后端错误，不显示演示数据。

当前交付修订：React 已统一迁入 `console/web`，旧 Vue 源码和产物直接废弃删除。下文旧 Vue 入口/旧类型路径是迁移基线，需从 Git 历史查看，不代表当前仍保留这些文件。正文 missing/阶段出口是早期任务记录，实际接口实现以当前后端为准。

本轮修复约定：BotOps 增量水位只随连续补偿推进，同步失败后实时帧不越过缺口推进水位；数据库成功结果与脱敏审计凭据写入业务事务内隐藏的 console_db_commit，独立任务库仅作副本；模型旧分钟桶使用完整分钟边界，维护任务补入切换当分钟，实时明细仅接收边界之后的调用。配置页面同时保护站内导航、浏览器离开和重新加载草稿。

状态：阶段 A 修订草案，待确认；工程构建/类型检查及认证边界测试已通过（用户报告，见第 21 节），完整功能验收未执行。本轮修订后未重跑检查。现有与拟新增能力分别列明，missing 不等于已实现。共享类型以 `web/src/lib/types` 为准；下文明确引用的旧接口类型只作为迁移基线，不允许新前端运行时依赖旧 Vue。

## 0. 通用约定

- API 基址：`/fxbot`。
- 鉴权：`POST /fxbot/auth/login` 获取 token；除 `/auth/login`、健康检查和媒体查询令牌接口外，请求带 `Authorization: Bearer <token>`。
- Token 存储键：`fxbot_console_token`。401 清凭证并回登录；403 显示权限不足，不无条件退出。
- 错误处理参考 gsuid_hub `src/lib/api.ts` 的 `getApiErrorMessage` 和 `backendReachability.ts`。统一导出 `getApiErrorMessage`、`BackendUnreachableError`、`isBackendUnreachable`。
- 消息优先级沿用参考：非空字符串、Error.message、对象 msg、detail 字符串、detail 校验数组中的 msg；增加 FxBot 的 message 字段，最后才用中文 fallback。页面使用 `toast.error(getApiErrorMessage(error, '保存失败'))` 或同一函数生成错误态，禁止用固定文案覆盖后端原因。
- FxBot 现有成功响应有直接 JSON 与 `{success:true,data}` 两种；client 保留原结构，领域 API 明确提取 data。HTTP 非 2xx 或 `{success:false,message}` 一律抛错。参考项目的 `{status,msg,data}` 属于 gsuid 协议，不给 FxBot 接口添加 status 封套。
- 参考 gsuid 区分网络失败、Vite 空 500、非 JSON 的 502/503/504 与后端 JSON 业务错误；JSON 的 5xx 保留业务原因，2xx 非 JSON/空 JSON 响应归为后端响应异常。二进制下载显式调用 `api.download()`，不走 JSON 解析。
- 认证缺失或失效统一返回 401，清 Token、取消在途请求并跳当前挂载路径的 `#/login`；403 仅表示业务权限不足。旧 Token 请求的迟到 401 不清除已经轮换的新 Token。WS 的握手/关闭码不等同于 HTTP 401，由领域封装处理鉴权关闭。
- 登录接口例外：`RequestOptions.authRedirect` 默认 true；authApi.login 显式传 false，用户名/密码错误的 401 只抛出后端原因，不清除已有 Token、不取消其他请求、不跳转。该选项同时控制 401 的清凭证与重定向，不能只禁用跳转。
- 链接 Token 沿用旧前端格式，仅从顶层 query 导入，例如 `/fxbot?token=...#/login`，导入后移除该参数并保留 hash；不支持 `#/login?token=...`，不从 hash query 读取凭证。
- 常规请求默认超时 30 秒，`timeoutMs:0` 明确禁用；消息上传使用 180 秒，文本学习提取使用 120 秒。调用方取消不 toast、不重试；超时/写入结果未知不得自动重投。POST NDJSON 无总时长超时，由调用方 signal、退出和 Token 变化取消。
- 时间：除特别说明外，Unix 秒；日期桶按 Asia/Shanghai。
- 分页：游标/页码由接口显式返回；前端不得根据数组长度推断是否还有下一页。
- ID：后端生成的会话身份键不在前端拆分；平台、Bot、目标仍显式传参。消息 ID、msg_idx、revision 不能混用。
- 媒体：展示统一走受保护的 `proxy/media` URL；页面不得自行拼接第三方裸链。
- 后端未实现的能力：在契约里标 `missing`，页面不得用假数据或假按钮补齐。

## 1. 页面与源码映射

| 页面 | 旧 Vue 入口 | 旧 API/主要源码 | 后端路由 | 状态 |
|---|---|---|---|---|
| 登录 | `views/LoginView.vue` | `api/auth.ts` | `routes/auth.py` | 现有 |
| Dashboard | `views/DashboardView.vue` | `api/index.ts` | `routes/membership.py`、`routes/stats.py`、`routes/system.py` | 现有，统计口径待统一 |
| 适配器 | `views/AdaptersView.vue` | `api/index.ts` | `routes/adapters.py` | 现有 |
| BotOps | `views/BotOpsView.vue` | `api/botops.ts` | `routes/botops.py` | 现有；会话分页、文件发送待补 |
| 插件配置 | `views/ConfigView.vue` | `api/index.ts` | `routes/config.py` | 现有 |
| 权限 | `views/PermissionsView.vue` | `api/index.ts` | `routes/permissions.py`、`routes/meta.py` | 现有 |
| 日志 | `views/LogsView.vue` | `api/index.ts` | `routes/logs.py` | 现有 |
| 消息统计 | `views/StatsView.vue` | `api/index.ts` | `routes/stats.py` | 现有；新增明细接口 |
| 缓存 | `views/CacheView.vue` | `api/index.ts` | `routes/cache.py` | 现有 |
| Provider | `views/ProviderView.vue` | `api/index.ts` | `routes/ai_providers.py` | 现有 |
| 人格 | `views/PersonasView.vue` | `api/index.ts` | `routes/personas.py` | 现有 |
| 对话设置 | `views/ChatSettingsView.vue` | `api/index.ts` | `routes/config.py` | 现有 |
| ChatReply | `views/ChatReplyView.vue` | `api/index.ts`、`types/api.ts` | `routes/chat.py` | 现有 |
| 学习 | `views/ChatMemoryView.vue` | `api/index.ts` | `routes/chat.py` | 现有 |
| Amemorix | `views/AmemorixView.vue` | `api/index.ts` | `routes/amemorix.py` | 现有 |
| LocalChat | `views/LocalChatView.vue` | `api/localChat.ts` | `routes/local_chat.py` | 现有 |
| 会员 | `views/MembershipView.vue` | `api/index.ts` | `routes/membership.py` | 现有 |
| 数据库 | 无 | 无 | 新增 `routes/database.py` | missing |

## 2. 登录

### POST `/fxbot/auth/login`

请求：

```json
{"username": "root", "password": "***"}
```

响应：

```json
{"token": "***", "username": "root", "must_change_password": false}
```

- 401：用户名或密码错误；
- 首次登录按 `profile` 的改密标记提示；
- token 只存 `fxbot_console_token`。

### GET `/fxbot/auth/me`

返回当前账户资料，用于刷新和首次改密提示。

### PUT `/fxbot/auth/password`

请求 `{"old_password": "...", "new_password": "..."}`；成功返回新 token，旧 token 立即失效。

## 3. Dashboard

数据来源混合，页面必须标明各卡片来源和统计口径。

| 接口 | 用途 |
|---|---|
| `GET /fxbot/membership/data` | 会员群、有效/即将到期/过期数量、待处理提醒 |
| `GET /fxbot/stats/today` | 今日发送、群/私聊、Bot 明细 |
| `GET /fxbot/stats/history?days=30` | 发送趋势 |
| `GET /fxbot/stats/model_usage?hours=24` | 模型调用/用量 |
| `GET /fxbot/system/status` | 运行状态 |
| `GET /fxbot/bots` | 在线 Bot 列表 |

空数据、接口失败和统计缺口必须区分显示。

## 4. 适配器

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/adapters` | 读取 OneBot/QQ 配置、账号、intent、监听地址 |
| PUT | `/fxbot/adapters` | 保存完整适配器配置；监听地址/端口变化提示重启 |
| PUT | `/fxbot/adapters/bots/switch` | 启用/停用某个账号 |

读/保存/切换均返回 `{config: RuntimeConfigPayload, revision:string, online:Array<{adapter:string,self_id:string}>, warning:string|null}`。保存体为 `{config,base_revision}`；切换体为 `{bot:'平台:账号',enabled:boolean}`。revision 跟随页面编辑快照；409 提示刷新且保留草稿，不自动覆盖。`RuntimeConfigPayload/QQBotPayload` 字段采用旧 `web/src/api/index.ts` 的同名接口迁移，不能仅提交修改片段。

请求/响应字段以 `routes/adapters.py` 和 `AdaptersView.vue` 为准；Secret 不得在日志或错误中回显，前端不得用脱敏值覆盖真实密钥。

## 5. BotOps

### 5.1 现有接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/botops/bots?refresh=0\|1` | 在线 Bot、头像、昵称、能力 |
| GET | `/fxbot/botops/groups?platform=&bot_id=&refresh=` | 群目标；QQ 官方以适配器群目录为准 |
| GET | `/fxbot/botops/privates?platform=&bot_id=` | 私聊目标 |
| GET | `/fxbot/botops/members?platform=&bot_id=&group_id=` | 群成员 |
| GET | `/fxbot/botops/forward?platform=&bot_id=&forward_id=` | 合并转发节点，仅展示 |
| GET | `/fxbot/botops/messages?platform=&bot_id=&group_id=&kind=&limit=&before_id=&after_id=` | 消息分页 |
| GET | `/fxbot/botops/changes?platform=&bot_id=&target_id=&kind=&cursor=` | 增量同步 |
| POST | `/fxbot/botops/send` | 发送消息 |
| POST | `/fxbot/botops/action` | 退群/禁言/踢人/全员禁言/撤回 |
| POST | `/fxbot/botops/pin` | 置顶 |
| GET | `/fxbot/botops/proxy?src=&thumb=&token=` | 媒体代理 |
| GET | `/fxbot/botops/media/{name}?token=` | 本地媒体 |
| WS | `/fxbot/botops/ws?token=` | 实时事件 |

`messages` 响应：

```json
{
  "items": [Message],
  "next_before": 123,
  "has_more": true,
  "cursor": 456
}
```

`items` 为倒序返回，前端渲染前转升序。`next_before` 是继续向上翻的游标；`has_more` 明确是否还有更早消息。

`send` 请求（第一版）：

```json
{
  "platform": "onebot11",
  "bot_id": "100",
  "target_type": "group",
  "target_id": "300",
  "text": "hello",
  "images": ["data:image/png;base64,..."],
  "videos": [{"data": "data:video/mp4;base64,...", "name": "a.mp4"}],
  "voices": [{"data": "data:audio/ogg;base64,...", "name": "a.ogg"}],
  "mentions": [{"user_id": "42", "name": "小明"}],
  "reply_to": "message-id"
}
```

第一版新增：

```json
{"files": [{"data": "data:application/octet-stream;base64,...", "name": "a.pdf"}]}
```

- 普通文件发送仅在平台具备 `Capability.FILE` 时开放；
- **不提供合并转发发送**；只提供 `forward` 读取展示。
- 新增 `BotOpsBot.capabilities.file:boolean`，现阶段后端明确返回 false，前端保持必填并禁用文件发送。Backend-History 在阶段 B 完成发送、校验、历史及临时文件清理后，才根据 Capability.FILE 返回真实能力，不允许只改能力字段为 true。共享 `SendPayload` 已包含 files，不代表当前发送链路已接入。
- 第一版文件每条最多 1 个、单个不超过 30 MiB；严格校验 base64、非空文件名及内容，使用临时文件调用平台文件能力并在 finally 清理。与其他内容混发的执行结果须按平台实际语义处理，部分成功时返回明确错误并禁止一键自动重发。
- send 成功 `{ok:true,message_id:string}`；文件接口不能获得消息 ID 时为空字符串，历史转换为 null。400 参数/平台执行失败，409 不支持，503 离线，502 上游未知失败。action 的 kick 使用 reject，whole_ban 使用 enabled，recall 使用 message_id；响应 `{ok:true}`。

`action` 请求：

```json
{
  "platform": "onebot11",
  "bot_id": "100",
  "action": "ban",
  "target_type": "group",
  "target_id": "300",
  "user_id": "42",
  "duration": 600
}
```

支持 `leave / ban / kick / whole_ban / recall`；后端最终校验平台能力和权限。

### 5.2 拟新增 `/fxbot/botops/sessions`

请求参数：

```text
platform, bot_id, kind=group|private|all, q, limit=30, cursor
```

响应：

```json
{
  "items": [Session],
  "total": 123,
  "has_more": true,
  "next_cursor": "opaque"
}
```

- 服务端先筛选/搜索再分页；
- 排序 `pinned DESC, last_time DESC, key ASC`；
- cursor 绑定筛选和快照；失效返回 409，前端从第一页重载；
- 现有 `/groups`、`/privates` 保留，旧页面/旧前端仍可用。

### 5.3 WebSocket

连接：`/fxbot/botops/ws?token=...`

客户端帧：

```json
{"action": "subscribe", "platform": "...", "bot_id": "...", "kind": "group", "target_id": "...", "cursor": 0, "version": 1}
{"action": "unsubscribe"}
{"action": "ping"}
```

服务端帧：

```json
{"type": "subscribed", "platform": "...", "bot_id": "...", "kind": "...", "target_id": "...", "version": 1}
{"type": "batch", "platform": "...", "bot_id": "...", "kind": "...", "target_id": "...", "version": 1, "data": [Message], "reset": false}
{"type": "activity", "data": [Activity]}
{"type": "resync", "platform": "...", "bot_id": "...", "kind": "...", "target_id": "...", "version": 1}
{"type": "error", "detail": "..."}
{"type": "pong"}
```

- 前端按 session key + id 合并；同 id 只接受更新 revision；
- batch 的 `version` 与当前订阅不一致时丢弃；
- `resync` 时通过 `/changes` 补齐，不能直接跳到未应用游标；
- 断线带抖动重连，最长 30s；401 停止重连。
- `/changes` 响应为共享 `MessageChanges`；WS 鉴权关闭码 1008 停止重连并重新校验 `/auth/me`，不是在浏览器 WS 对象上读取 HTTP 401。

## 6. 插件配置

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/config/tabs` | 插件配置 tab 列表 |
| GET | `/fxbot/config/chat` | chat 段动态表单 |
| GET | `/fxbot/config` | 完整配置 |
| PUT | `/fxbot/config` | 保存配置并触发热加载 |

字段结构来自 `get_ui_schema`/配置 schema；前端按 schema 渲染，不硬编码插件字段。保存失败显示后端原文；未保存离开需提示。

`GET /config` 返回各配置段及 `revisions:Record<string,string>`；PUT 提交配置段和 `base_revisions`，成功返回 `{success:true,revisions}`。revision 必须与所编辑的快照绑定；409 保留草稿、要求回读冲突版本，不能后台换 revision 后重试写入。动态 schema 参考 `web/src/types/schema.ts`，现有配置表单输出以 `console/schemas` 为准。

## 7. 权限

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/permissions` | 全局/插件/命令权限 |
| PUT | `/fxbot/permissions` | 保存权限 JSON |
| GET | `/fxbot/plugins` | 插件显示名映射 |
| GET | `/fxbot/commands` | 插件到命令显示名的映射 |

保存后必须回读或使用响应确认；JSON 错误不得部分写入。

权限 GET/PUT 使用旧 `web/src/types/api.ts` 的 `PermissionConfig`，PUT 原样提交完整配置，返回 `{success:true}`；元数据分别为 `Record<string,string>` 和 `Record<string,Record<string,string>>`，没有 `/meta` 前缀。

## 8. 日志

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/logs/history?level=&keyword=&since=&until=&page=&page_size=` | 历史日志，INFO 以上 |
| DELETE | `/fxbot/logs/history` | 清空历史 |
| GET | `/fxbot/logs/level` | 当前实时采集级别 |
| PUT | `/fxbot/logs/level` | 修改实时采集级别 |
| GET | `/fxbot/logs/stream?token=` | SSE 实时日志，支持 Last-Event-ID |

- `level` 是最低级别；
- SSE 断线重连携带最后事件 ID；
- 历史与实时边界不能重复插入；
- 修改采集级别只影响实时缓冲，不落库。
- 时间例外：history 的 since/until 为 Unix **毫秒**，响应条目包含 ts_ms。响应 `{items:LogHistoryItem[],total,page,page_size}`，类型迁移自旧 `api/index.ts` 的 `LogHistory/LogHistoryItem`；SSE ID 是 `boot:seq`，不是历史库 id，进程更换后按服务端快照重放并去重。

## 9. 统计

现有：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/stats/today` | 今日发送/群/私聊/Bot 明细 |
| GET | `/fxbot/stats/history?days=` | 发送趋势 |
| GET | `/fxbot/stats/model_usage?hours=` | 模型调用用量 |

新增（Backend-Stats 实现；结构以 `lib/types/contracts.ts` 为准）：

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/fxbot/stats/overview?from=&to=` | 收发、活跃群/用户、错误、AI 调用 |
| GET | `/fxbot/stats/daily?from=&to=&platform=&bot_id=&kind=&target_id=&limit=&cursor=` | 日聚合明细 |
| GET | `/fxbot/stats/ranking?dimension=group\|user\|route&from=&to=&limit=` | 排行 |
| GET | `/fxbot/stats/health` | 采集队列/丢弃/失败状态 |

统计口径：

- 消息量按逻辑消息，不把接收/路由/发送生命周期相加；
- 发送量按成功发送操作，失败尝试单列；多附件仍算一次；
- 模型调用按上游尝试，重试/fallback 分开；
- 活跃用户跨群重新去重；
- 缺口必须显示，不能伪装 0。

### 9.1 新查询响应与历史数据

- from/to 为北京时间日期 `YYYY-MM-DD`，包含首尾两天；最多 365 天，错误范围返回 400。overview/daily 共享 `StatsQuery` 过滤项，overview 返回 `StatsOverview`；daily 返回 `StatsDailyPage`，默认 100、最多 500 条，排序 day/platform/bot_id/kind/target_id 升序，cursor 绑定完整 query，失效返回 409。
- ranking 返回 `StatsRanking`，固定按入站消息量 received 降序、key 升序，limit 默认 20/最多 100；历史汇总无法提供排名时返回空 items 并标 coverage 缺失，不能编造历史排名。
- health 返回 `StatsHealth`；dropped/write_failures 是本进程累计，degraded_since 是最近一次可见采集缺口起点。历史缺口需持久化并影响 coverage.complete，不能重启后恢复成“完整”。
- coverage 用 source/cutover_at/complete/missing_dimensions 描述来源与缺失。未知指标为 null；指标模型及所有响应字段见 `contracts.ts`，前端不得把 null 转成 0。active_users/active_groups 在所选范围重新去重，不能直接求和日桶。
- 原有 today/history/model_usage 继续返回旧 `StatsToday/StatsHistory/ModelUsage` 类型，不能让新页面与旧页面各自猜测形状。
- `model_task_usage` 为分钟聚合（request_count/failure_count/success_duration），保持原表，不导入单次调用明细 model_usage、不展开伪造 call_id。查询按切换点分段，将旧聚合和新明细汇总成同一指标；缺失 token 仍为 null。

## 10. 缓存

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/cache` | 进程内存/缓存域统计 |
| GET | `/fxbot/cache/keys?domain=&limit=` | 键列表 |
| POST | `/fxbot/cache/clear` | 清理缓存域/键 |

无指标时显示未知，不能以 0 代替。

## 11. Provider

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/ai_chat/providers` | Provider 列表、默认模型 |
| POST | `/fxbot/ai_chat/provider` | 新增 |
| PUT | `/fxbot/ai_chat/provider/{name}` | 编辑 |
| DELETE | `/fxbot/ai_chat/provider/{name}` | 删除 |
| POST | `/fxbot/ai_chat/provider/{name}/default` | 设默认 |
| GET | `/fxbot/ai_chat/routing` | 任务路由 |
| PUT | `/fxbot/ai_chat/routing/{task}` | 修改任务路由 |

现有 Provider 列表是 `{success:true,data:ProviderListData}`，写入请求采用旧 `ProviderPayload`，routing 采用旧 `ModelRoutingData`；这些类型位于 `web/src/types/api.ts`。失败是 HTTP 200 的 `{success:false,message}`，由 client 统一抛错；成功封套保留，由领域 API 提取 data。

当前后端 GET 仍返回 api_key 原值；“不回显密钥”是待实现变更，归 Backend-AI。目标响应移除 api_key、保留 has_api_key；编辑不修改密钥时省略 api_key，后端保留原值，不把脱敏字符提交为值。

## 12. 人格

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/ai_chat/personas?refresh=` | 人格列表 |
| POST | `/fxbot/ai_chat/persona` | 新建 |
| PUT | `/fxbot/ai_chat/persona/{key}` | 编辑 |
| DELETE | `/fxbot/ai_chat/persona/{key}` | 删除 |
| GET | `/fxbot/ai_chat/knowledge/{persona}/stats` | 知识库统计 |
| POST | `/fxbot/ai_chat/knowledge/{persona}/text` | 导入文本 |
| DELETE | `/fxbot/ai_chat/knowledge/{persona}` | 清空知识库 |

人格列表返回 `{default:string,items:Record<string,string>}`，新增 `{key,desc}`、编辑 `{desc}`，写入成功 `{success:true,message:string}`。知识库三条路由当前均返回 501，标记 missing，不能因有路由就判定已实现；Backend-AI 实现后才允许对应页面验收。

知识库目标契约：stats 返回 `{persona_name:string,count:number}`；导入 `{text:string,source:string}` 返回 `{success:true,message:string,count:number}`，text 为 1～100000 字符，source 默认 webui_import；DELETE 返回 `{success:true,message:string}`。记录按人格隔离，清空不删除人格或聊天记忆，缺少人格 404、参数错误 400、存储不可用 503。Backend-AI 负责落实存储和实际对话检索接入，只有存入数据而不用于检索不能算实现。

## 13. 对话设置

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/config/chat` | chat 段 schema |
| GET | `/fxbot/config` | 当前配置 |
| PUT | `/fxbot/config` | 保存并热加载 |

## 14. ChatReply

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/chat/tenants` | 有会话的租户列表 |
| GET | `/fxbot/chat/session?tenant=` | 会话设置 |
| PUT | `/fxbot/chat/session` | 保存会话设置 |
| GET | `/fxbot/chat/session/digest?tenant=` | 会话摘要/身份 |
| GET | `/fxbot/chat/messages?tenant=&limit=` | 最近消息 |
| GET | `/fxbot/chat/planner?tenant=&limit=` | Planner 样本 |
| GET | `/fxbot/chat/gate?tenant=&limit=` | 主动接话门控 |
| GET | `/fxbot/chat/trace?tenant=&limit=` | 轮次追踪 |
| GET | `/fxbot/chat/model_traces?tenant=&limit=` | 模型追踪 |
| GET | `/fxbot/chat/model_traces/detail?path=` | 单条追踪详情 |

`path` 必须是后端登记的追踪路径，禁止前端传任意文件路径。

## 15. 学习

| 方法 | 路径 | 说明 |
|---|---|---|
| GET/PUT/DELETE | `/fxbot/chat/style?tenant=` | 群风格 |
| GET/POST | `/fxbot/chat/jargon?tenant=` | 黑话列表/新增 |
| DELETE | `/fxbot/chat/jargon/{id}?tenant=` | 删除黑话 |
| GET/POST | `/fxbot/chat/expression?tenant=` | 表达列表/新增 |
| POST | `/fxbot/chat/expression/learn/prepare` | 从文本学习预检 |
| POST | `/fxbot/chat/expression/learn/extract` | 执行学习 |
| POST | `/fxbot/chat/expression/import` | 导入表达 |
| DELETE | `/fxbot/chat/expression/{id}?tenant=` | 删除表达 |
| PATCH | `/fxbot/chat/expression/{id}?tenant=&rejected=` | 审核表达 |
| GET/POST | `/fxbot/chat/emoji?tenant=` | 表情列表/上传 |
| DELETE | `/fxbot/chat/emoji/{hash}?tenant=` | 删除表情 |
| PATCH | `/fxbot/chat/emoji/{hash}?tenant=` | 更新表情属性，字段以现有路由为准 |
| POST | `/fxbot/chat/emoji/batch-delete` | 批量删除 |
| GET | `/fxbot/chat/emoji/{hash}/image?tenant=` | 原图 |
| GET | `/fxbot/chat/emoji/{hash}/thumbnail?tenant=` | 缩略图 |

列表分页参数由现有路由提供（status/search/limit/offset 等），前端不得只在前端过滤。

## 16. Amemorix

按 `routes/amemorix.py` 分组：

- 状态/运行：`GET /status`、`GET /runtime`、`POST /runtime/self-check`、`GET/PUT /config`；
- 查询：`GET /records`、`GET /records/{type}/{id}`、`DELETE /records/{type}/{id}`、`GET /sources`；
- 记忆流：`GET /episodes`、`GET /profiles`、`GET /profiles/{id}`、`GET /graph`、`GET /graph/node`、`GET /timeline`；
- 回收/修正：`GET /recycle`、`POST /recycle/restore`、`POST /recycle/purge`、`GET /corrections`、`POST /corrections/preview`、`POST /corrections/execute`、`POST /corrections/rollback`；
- 导入导出：`GET /bundles`、`GET /bundles/inspect`、`POST /bundles/export`、`POST /bundles/import`、`POST /bundles/uninstall`、`GET /bundles/file`；`GET /imports`、`GET /imports/settings`、`GET /imports/{task}`、`POST /imports/paste`、`POST /imports/upload`、`POST /imports/{task}/cancel`、`POST /imports/{task}/retry`；
- 图片：`GET /images`、`GET /images/status`、`POST /images/retry`、`POST /images`、`GET /images/{id}/detail`、`DELETE /images/{occ}`、`GET /images/{occ}/file`。

`tenant` 必填；文件下载使用现有受保护 URL，不接受任意路径。

## 17. LocalChat

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/local-chat/options` | 人格/模型选项 |
| GET | `/fxbot/local-chat/{conversation}` | 会话历史 |
| POST | `/fxbot/local-chat/{conversation}/messages` | NDJSON 流式发送 |
| POST | `/fxbot/local-chat/{conversation}/stop` | 停止指定 message_id |
| DELETE | `/fxbot/local-chat/{conversation}` | 清空 |

发送请求：

```json
{"text": "...", "message_id": "uuid", "nickname": "控制台用户", "persona": "", "provider": ""}
```

流式响应为 `application/x-ndjson`，每行一个事件；停止必须调用服务端 stop，不能只取消浏览器读取。

conversation/message_id 为 UUID；text 1～8000 字符，nickname 1～32，persona/provider 最多 100。流帧采用旧 `LocalChatEvent`（accepted/message/status/error/done/heartbeat），历史采用 `LocalChatState`；停止体 `{message_id}` 返回 `{stopped:boolean}`；清空返回 `{success:true,history_cleared:boolean}`，忙碌/渠道拒绝返回 409。UUID 去重语义保留，同轮重试不得换 message_id 伪造新请求。

## 18. 会员

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/fxbot/membership/groups` | 会员群列表 |
| GET | `/fxbot/membership/data` | Dashboard/会员汇总 |
| GET | `/fxbot/membership/codes` | 续费码列表 |
| POST | `/fxbot/membership/generate` | 控制台生成续费码 |
| POST | `/fxbot/membership/extend` | 控制台快速续费 |
| POST | `/fxbot/membership/remind` | 单群提醒 |
| POST | `/fxbot/membership/notify` | 批量通知 |
| POST | `/fxbot/membership/leave` | 退群 |
| DELETE | `/fxbot/membership/groups/{id}` | 删除群记录 |
| POST | `/fxbot/membership/job/run` | 立即运行维护任务 |
| POST | `/fxbot/membership/codes` | 生成续费码 |
| POST | `/fxbot/membership/groups/{id}/extend` | 续费 |
| PUT | `/fxbot/membership/groups/{id}` | 新增/编辑群记录 |

批量通知 POST `/membership/notify` 请求 `{request_id:UUID,group_ids:string[],text:string,images?:string[]}`，返回持久任务 `{task_id,status:'running'|'completed',sent,failed,items}`；GET `/membership/notify/{task_id}` 查询原任务。每项包含 group_id/status/success/error；状态为 pending/sending/succeeded/failed/unknown。相同 ID 与相同内容返回原任务，不重复发送；相同 ID 内容不同返回 409。前端持久保存任务 ID，断线后查询，不能恢复发送按钮重投整批；新建通知需明确选择。服务重启后 sending 标为 unknown，pending 标为未发送失败，均不自动重发。任务表为 fxbot.db 的 membership_notify_tasks，不保存图片/正文，只存请求摘要、目标及进度结果，数据库编辑页隐藏该表。会员记录写入后触发 membership_guard 缓存失效，发送通知本身不修改会员状态。

联网服务的密钥保留仅按同名服务匹配，禁止按列表位置回填。改名必须重新输入密钥；编辑其他字段或重排列表可保留同名服务密钥。直接 Provider 的嵌入、STT、TTS、摘要调用统一采集到 model_usage，TaskProvider 已有明细采集不再套第二层上下文，避免重复计数。LocalChat 的重试 ID 与 text/nickname/persona/provider 绑定，改变任一内容生成新 ID，重复响应不清除新草稿。

通知汇总额外返回 unknown（待核对数量），failed 仅统计确定失败，不把发送结果未知计成确定失败。查询任务返回 404 时可复用原 request_id 再登记，不能通过生成新 ID 猜测重试。权限迁移在新文件缺失时优先读取并校验旧配置，目标写入全部成功后才清理来源；新旧文件同时存在且未确认来源已迁移时保留旧文件，不以默认配置覆盖旧权限。

## 19. 数据库（新增）

前缀 `/fxbot/database`，采用方案 A：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/databases` | 注册库列表（fxbot + 插件显式注册） |
| GET | `/{db}/tables` | 表列表 |
| GET | `/{db}/table/{table}` | 表结构 |
| GET | `/{db}/table/{table}/rows?page=&per_page=&search=&order=` | 分页行 |
| POST | `/{db}/table/{table}/rows` | 新增 |
| PUT | `/{db}/table/{table}/rows/{pk}` | 编辑（带原行版本） |
| DELETE | `/{db}/table/{table}/rows/{pk}` | 删除 |
| POST | `/{db}/table/{table}/import.csv` | CSV 预检/提交 |
| GET | `/{db}/table/{table}/export.csv` | CSV 导出 |
| GET | `/{db}/backups` | 备份列表（仅 ID/时间） |
| POST | `/{db}/backup` | 手工备份 |
| GET | `/{db}/tasks/{task_id}` | 查询写任务结果，不重投写请求 |

- 不接受任意文件路径；`db` 只能来自注册表；
- 系统表/无主键表/统计内部表/审计表只读；
- 业务表逐表登记并调用领域服务校验；
- A-Memorix、history、logs、未注册库一律拒绝；
- 写前在线备份；失败拒写；审计不可由页面删除；
- 无裸 SQL / DDL；CSV 上限 10MB/10000 行，事务提交。

### 19.1 冻结请求与响应

- 库列表 `{items:DatabaseInfo[]}`，表列表 `{items:DatabaseTable[]}`，表结构 `DatabaseSchema`，行分页 `DatabaseRows`；完整字段定义在 `lib/types/contracts.ts`。
- rows 的 search 为字符串；order 为 JSON 数组 `[{column,direction:'asc'|'desc'}]`；filters 为 JSON 数组 `[{column,operator:'eq'|'contains'|'is_null',value}]`，字段类型不支持的操作返回 400。page 从 1 开始，per_page 默认 50、最多 200，服务端追加主键排序。
- pk 为后端生成的 base64url JSON 主键对象，保留类型并完整编码复合主键；前端不拆解 pk。无主键表 pk=null、actions 不包含写操作。
- POST 体 `{request_id:UUID,values:Record<string,DbValue>}`；PUT 体 `{request_id:UUID,version:string,values:Record<string,DbValue>}`，只传显式修改字段；DELETE 无 body，通过 query 传 request_id/version。值类型、可写列和版本在后端校验，冲突 409；响应统一 `DatabaseWriteResult`。
- 同一 db 下 request_id 唯一，服务端保存请求摘要及任务结果；相同 ID/不同请求返回 409，相同请求返回原结果，不再次备份或写入。超时后 GET tasks/{request_id}，404 表示未登记，需人工确认后才能重新提交。
- CSV preflight：multipart 的 mode=preview/file，返回 `CsvPreview`；mode=commit/preview_id/request_id 提交已预检的不可变文件快照，返回 `DatabaseWriteResult`。preview 有效 10 分钟且绑定用户、库和表，有 errors 时禁止提交；提交前重新校验权限与冲突。第一版只新增，不隐式 upsert。
- 行写入及 CSV 同步返回最终结果；断线后通过任务查询确认。任务状态采用 `DatabaseTask`，task_id=request_id。提交前允许丢弃预检，提交后不提供中途取消，避免半批写入。
- backups 返回 `{items:Array<{id:string,created_at:number}>}`，手工备份 POST 体 `{request_id:UUID}` 返回 `{backup_id:string}`；导出为 UTF-8 CSV，用 api.download 获取 Blob。
- 400 参数/CSV 校验，401 认证，403 表/字段禁止，404 未注册或资源不存在，409 版本/任务/预检冲突，503 备份或存储不可用。页面所有写入口按 actions 控制，后端最终强制校验。

### 19.2 核心库逐表权限

表存在性按启动时实际 schema 判断，不为本页面创建业务表。下表为第一版权限；其余已发现表只读；系统内部敏感表可完全隐藏。插件库另外显式注册，绝不自动继承核心表权限。

| 表 | 读取/导出 | 新增 | 修改 | 删除 | CSV 导入 | 写入处理 |
|---|---|---|---|---|---|---|
| membership_groups | 是 | 是 | 是 | 是 | 是 | 复用 membership_service 的 upsert/delete 规则，提交后 invalidate；仅 group_id/status/expires_at/managed_by_bot/remark 可写，group_id 修改禁止 |
| botops_targets | 是 | 否 | 是 | 否 | 否 | 仅 pinned，复用 bot_ops.set_pinned，目标身份不可修改 |
| renew_codes、renew_records | 脱敏 | 否 | 否 | 否 | 否 | 生成/核销与续费仍走会员业务接口 |
| qq_groups | 是 | 否 | 否 | 否 | 否 | 适配器目录维护 |
| session_bot、session_scene、session_user、session_identity | 脱敏 | 否 | 否 | 否 | 否 | 运行时关系维护 |
| chat_person、chat_message、chat_recall_tombstone、chat_turn、chat_turn_item | 脱敏 | 否 | 否 | 否 | 否 | 聊天/记忆服务维护 |
| chat_session_state、chat_job_cursor、chat_style、chat_jargon、chat_expression | 脱敏 | 否 | 否 | 否 | 否 | 对应 AI 页面提供业务操作 |
| chat_planner_sample、chat_emoji、chat_trace、model_task_usage | 脱敏 | 否 | 否 | 否 | 否 | 各业务服务维护 |
| meme_generation_records | 脱敏 | 否 | 否 | 否 | 否 | 插件维护 |
| stats_event、stats_daily、model_usage、统计水位/日用户去重表 | 脱敏 | 否 | 否 | 否 | 否 | 统计服务维护 |
| schema/版本/数据库写任务/审计表 | 不展示 | 否 | 否 | 否 | 否 | 系统维护 |

Backend-DB 的行写入、领域校验、审计、request_id 结果须使用同一事务；不得直接调用会自行提交的服务后再假装还能回滚。需要将既有服务事务入口拆出时由 Coordinator 协调文件所有权。缓存失效在提交后执行，失败在 result.warnings 明示且安排重试，不把已提交的写入报告成可安全重投的失败。

## 20. 后端缺口

| 能力 | 负责人 | 状态 |
|---|---|---|
| `/botops/sessions` 分页/搜索/快照游标 | Backend-History | missing |
| 历史 payload segments + 旧字段读取转换 | Backend-History | missing |
| `/botops/send` 普通文件 | Backend-History | missing |
| 统计表/采集/聚合/迁移 | Backend-Stats | missing |
| 统计新查询接口 | Backend-Stats | missing |
| 数据库注册/CRUD/CSV/备份/审计 | Backend-DB | missing |
| 人格知识库真实存储与检索、Provider 密钥响应脱敏 | Backend-AI | missing |
| 会员批量通知逐项结果（保留 sent/failed） | Backend-AI | missing |

## 21. 阶段 A 出口清单

- [x] 18 页与源码/路由映射；
- [x] 通用鉴权、gsuid 错误处理方式、分页、时间、媒体约定；
- [x] BotOps 现有接口、WS 帧、会话分页、文件发送边界；
- [x] 统计口径与旧数据映射；
- [x] 数据库方案 A 写入边界；
- [x] 后端缺口及负责人；
- [x] `web` 脚手架、共享类型、API client、路由元数据；
- [x] 记录参考源版本/哈希（`2e6326c`）；
- [x] 明确统计新响应、数据库逐表权限/写任务协议和 AuthContext 接口；
- [ ] 现有接口完整领域类型迁入新前端，并逐项核对请求/响应样例；
- [x] 阶段 A 类型检查、构建及认证边界检查通过（用户报告；本轮修订后未重跑，完整 test_console 未全绿，见下）；
- [ ] 团队确认本契约；
- [ ] 进入阶段 B。

参考源：`temp/gsuid_hub`，`2e6326ca986dc2feeb54792ca4d4b3911c091774`，2026-12-13。

### 21.1 已报告的工程检查结果

2026-12-14 用户报告：`npm run type-check`、`npm run build`、`test_protected_routes_share_the_same_bearer_boundary` 通过。`test_console` 另有 3 个失败：`test_botops_ws_subscribe_and_push`、日志数据库相关用例（用户简写为 `test_log_database...`）、插件元数据相关用例（用户简写为 `test_plugin_metadata...`，涉及 pokecatch/repeat）。用户判断其与本次 auth 改动无关；尚未通过基线对比独立确认。本记录不代表完整功能验收通过，也不代表本轮后续修订已重新检查。

> 本文件为阶段 A 产物。页面 Agent 只能按此契约实现；发现字段不一致先改本文件并由 Coordinator 确认，不能私自在页面里猜字段。

## 22. 共享 AuthContext 与既有类型迁移

Coordinator 提供 `contexts/AuthContext.tsx` 的 AuthProvider/useAuth：status 为 loading/anonymous/authenticated/error；profile 为 AuthProfile|null，包含 username/must_change_password；error 为 Error|null，保留 BackendUnreachableError 类型，Shell 可用 isBackendUnreachable 区分后端不可达，并用 getApiErrorMessage 显示原因；提供 refresh/login/changePassword/logout。网络失败进入 error 且保留凭证，可 refresh 重试，不把后端不可达当成已登录或无数据。Shell 按此实现登录和首次改密 UI；路由守卫由 Coordinator 接入，不由 ScaffoldPage 充当正式守卫。

登录/改密后 Token 变化时由 TOKEN_CHANGED_EVENT 触发一次资料刷新；返回与操作前相同的 Token 时，由操作方法手动 refresh，避免双请求，也覆盖重复登录返回同一 Token 的情况。Token 变化分支的 login/changePassword 完成表示认证请求完成，资料可能仍在 loading；Shell 必须按 status 决定跳转和渲染，不能把方法返回当成 profile 已就绪。

新前端的 client 接口为 api.get/post/put/patch/delete/postForm/download、streamNdjson、sseUrl/wsUrl；Token 轮换/清理发送 `fxbot:token-changed`，领域 WS/SSE 封装必须关闭旧连接。main 在渲染前导入链接 Token 并清除 URL 参数。

既有大结构迁移来源：`web/src/types/api.ts`（统计、缓存、权限、Provider、ChatReply、学习、Amemorix、LocalChat）、`web/src/types/schema.ts`（动态配置）、`web/src/api/index.ts`（各领域请求签名及 Adapter/日志结构）、`web/src/api/botops.ts`（群/成员/转发）、`web/src/api/localChat.ts`（流式操作）。迁移时必须比对当前后端，旧文件也可能有失效入口；例如知识库 501 不能按旧声明当成功能力。尚未逐项迁入的结构保留在出口待办，不能宣称所有契约已完成冻结。
