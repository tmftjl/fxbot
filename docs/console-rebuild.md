# FxBot 控制台重构方案

## 1. 目标

把现有 Vue + Element Plus 控制台整体替换为参考 `temp/gsuid_hub` 的 React 控制台：

- React 18 + Vite + TypeScript；
- Tailwind + shadcn/ui；
- gsuid_hub 的 layout、侧边栏、主题、卡片、表格、图表、输入框、右键菜单；
- 第一版即最终版：所有页面真实接入现有 FxBot 后端，不做“迁移中/占位”页面；
- 中文单语言，不做 zh/en/ja i18n；
- 旧 Vue 控制台直接删除，React 控制台使用原 `src/fxbot/console/web`；不保留旧目录、临时预览入口或双路加载。需要查看旧实现时查 Git 历史；
- 完整版通过功能、视觉和回滚验收后上线；阻塞问题在切换前解决，上线后的非阻塞问题单独修复。
- 本项目按个人使用部署，工期不是硬约束；以阶段出口、真实接口和验收结果为准，不承诺固定天数/小时。

## 2. 页面范围（18 个）

| 分类 | 页面 | 功能 |
|---|---|---|
| 框架 | 登录 | 用户名/密码登录，Bearer Token |
| 概览 | Dashboard | Bot/群运行状态、会员概览、消息趋势、发送明细 |
| 运维 | 适配器配置 | OneBot 地址/端口/令牌、反向 WS、账号开关；QQ Bot AppID/Secret、接入方式、intent、账号增删改 |
| 运维 | BotOps | 会话/消息、发送、引用、图片/视频/语音/普通文件、合并转发展示、撤回、群成员、禁言、踢人、全员禁言、WS；不发送合并转发 |
| 运维 | 插件配置 | 每个插件的动态表单、保存、热加载 |
| 运维 | 权限管理 | 全局/插件/命令等级、场景、黑名单、JSON 编辑 |
| 运维 | 运行日志 | 实时/历史日志、级别、关键字、时间范围、来源过滤 |
| 统计 | 消息统计 | 今日发送、群/私聊、近 30 天趋势、Bot 明细、模型调用 |
| 统计 | 缓存 | 进程内存、缓存域明细、键列表、TTL、命中率、清理 |
| AI | Provider | 模型、密钥、能力、超时、默认模型、联网搜索、fallback |
| AI | 人格管理 | 人格增删改、身份/特征/风格、知识库 |
| AI | 对话设置 | chat 段参数、保存热加载 |
| AI | ChatReply | 会话设置、Planner、门控、Trace、思考过程 |
| AI | 学习 | 表达、黑话、表情包、按会话隔离、从文本学习 |
| AI | Amemorix | 查询、图片、记忆流、导入导出、检修、批量修正、抹除 |
| AI | LocalChat | WebUI 直接对话、流式、停止、人格/模型选择 |
| 业务 | 会员续费 | 群到期、续费码、新增/编辑群组、快速续费、批量通知 |
| 系统 | 数据库 | fxbot.db 表浏览/编辑/CSV；注册的插件库可编辑 |

旧 Vue 页面全部重写，不保留旧统计/缓存实现；功能和数据保留。

### 2.1 gsuid_hub 复用范围

参考源为本仓库 `temp/gsuid_hub`。开工时记录参考源版本；若该目录没有独立版本信息，则记录所用文件及内容哈希。该目录只作为参考，不在其中实施 FxBot 改造。

- 参考版本：`2e6326ca986dc2feeb54792ca4d4b3911c091774`（2026-12-13）。不复制其业务 API。

| 内容 | 参考源码 | FxBot 处理方式 |
|---|---|---|
| 页面壳、侧栏、移动导航 | `src/components/layout/AppLayout.tsx`、`AppSidebar.tsx`、`MobileTabBar.tsx`、`PinnedPage.tsx` | 迁移布局与交互，替换导航、品牌及系统操作；路由只注册本方案的 18 页 |
| 主题与背景 | `src/contexts/ThemeContext.tsx`、`src/index.css`、相关滤镜和背景组件 | 保留 light/dark 及 solid/glassmorphism/luminous/liquid 四种样式；迁移 CSS 变量、背景层和所需 SVG 滤镜依赖 |
| 通用控件 | `src/components/ui` | 按依赖迁移按钮、卡片、表格、弹窗、菜单、分页、Tab 等；统一使用已有封装，不各页另写同构控件 |
| 动态配置 | `src/components/config` | 复用表单结构和交互，字段来源、校验及保存语义使用 FxBot 配置协议 |
| BotOps | `src/pages/SessionManagementPage.tsx`、`src/components/session-chat` | 复用真实会话布局、消息行、段渲染、输入框、右键菜单；数据模型和同步逻辑使用 FxBot 契约 |
| 数据库 | `src/pages/DatabasePage.tsx` | 复用表选择、筛选、分页、编辑和 CSV 交互；不复制 gsuid 插件库发现逻辑 |
| 概览与统计 | `src/pages/Dashboard.tsx`、`AIStatisticsPage.tsx` | 复用图表和卡片组织方式，指标来自 FxBot 统计接口 |

- 主题偏好保存在浏览器 `fxbot_console_theme`，由 Shell 提供统一设置入口；主题不单独建页面，本次不新增主题后端，不连接 gsuid 的 `themeApi`。
- 所有展示文案直接改为中文；移除迁移组件中的 `LanguageContext`、翻译 key 及三语言资源，不保留固定中文的伪 i18n 层。
- 不迁移 gsuid 的登录加密握手、角色系统、Core API、demo mock、插件商城、自动更新、早柚协议和虚拟会话存储。
- `SessionManagementPage` 中的虚拟聊天不并入 BotOps；LocalChat 使用 FxBot 现有接口独立实现。
- 参考 `SegmentView` 使用 `url`，FxBot 统一使用本方案的 `src`；迁移时直接修改组件契约，不增加两套字段探测。`MessageRow` 内的数据请求移到 FxBot 领域 API 层。
- 页面骨架统一采用 `PinnedPage`、全高卡片或内部滚动布局；保留参考项目的标题、间距、亮色白遮罩/暗色黑遮罩和窄屏布局规范。
- 迁移后不得残留 `/api/history/chat`、`/ws/webconsole_livechat`、`/app/` 或 gsuid 品牌资源的业务引用。

## 3. 技术架构

```text
FastAPI /fxbot/* + WS
        ↑
React 控制台（新）
  src/fxbot/console/web/
```

- 路由：createHashRouter，基础路径 `/fxbot`；使用数据路由的导航拦截保护配置草稿；
- 鉴权：沿用 FxBot `/auth/login`、`/auth/me`、`/auth/password`；保留首次改密提示、密码修改后 Token 轮换，以及链接 Token 导入后立即从地址栏移除的行为；存储键仍为 `fxbot_console_token`；
- HTTP：统一 `lib/api/client.ts`，页面不散落 fetch；
- WebSocket：`/fxbot/botops/ws` 适配为消息流；
- 构建产物由 FastAPI 静态挂载；
- 当前目录只保留 React 控制台，旧 Vue 源码和产物已废弃删除。

### 3.1 目录与共享边界

```text
web/
  src/
    components/{ui,layout,config,session-chat}/
    contexts/                 # Auth、Theme、未保存修改提示
    pages/                    # 按第 2 节业务域拆目录
    router/
    lib/api/{client,auth,botops,stats,database,...}.ts
    lib/types/                # 后端响应及共享领域类型
    lib/utils.ts
    styles/
```

- API 基址固定 `/fxbot`；生产前端资源基址为 `/fxbot/`。Hash 路由内使用 `/login` 等路径，不重复拼 `/fxbot`。
- `client.ts` 统一 HTTP、JSON/文件响应、POST 流式读取、超时与取消。错误处理迁移 gsuid_hub 的 `getApiErrorMessage` 和后端不可达分类，并适配 FxBot 的 `{success:false,message}`；页面 toast/错误态统一调用该函数，不能覆盖后端原因。401 清凭证、关闭长连接并跳 Hash 登录路由；403 显示业务权限不足。
- 日志 SSE、BotOps WS、LocalChat 流式消息各有领域封装，统一使用当前 Token；媒体按现有受保护 URL 规则加载。页面卸载、退出登录及 Token 轮换时回收连接和请求。
- 上传保留现有大小/数量约束及长超时；写操作不自动重试。网络中断导致结果未知时提示刷新确认，不自动重发消息或批量通知。
- 新项目沿用 FxBot 的 npm 工作流并提交唯一 `package-lock.json`；不复制参考项目的 pnpm 锁文件。Coordinator 在脚手架阶段锁定依赖版本和脚本。
- 开发服务资源 base 使用 `/`，仅 API `/fxbot` 代理到后端；正式构建 base 固定为 `/fxbot/`，不再维护临时预览基址。

### 3.2 开工前契约清单

Coordinator 先生成 `docs/console-api-contracts.md`，由前后端负责人确认后才分发页面任务。本文中的新增接口均为拟定契约，不表示当前已实现。

每个操作必须记录：旧 Vue 入口、后端路由/源码位置、复用或新增、请求和响应示例、空值/时间单位、分页排序、错误状态、取消行为、负责人和验收用例。以当前 FxBot 路由和旧页面为功能基线，不能把参考项目 API 当成已存在的 FxBot 能力。

重点逐项列出：登录与改密、适配器账号 CRUD、配置保存与热加载、权限保存、日志 SSE、BotOps 全部操作、Provider/人格、ChatReply、学习、Amemorix 导入导出与抹除、LocalChat 流式/停止、会员批量通知、统计、缓存清理、数据库读写。发现缺失后端能力时必须分配后端任务后再开工，不能由页面 Agent 用假数据补齐。

## 4. 数据模型

### Session

```ts
interface Session {
  key: string;                 // 后端生成的会话身份键，前端不解析
  platform: string;
  bot_id: string;
  kind: "group" | "private";
  target_id: string;
  name: string;
  avatar: string;
  pinned: boolean;
  note?: string;
  last_time: number;
  last_preview: string;
  message_count: number;
}
```

### Message

```ts
interface Message {
  id: number;
  platform: string;
  bot_id: string;
  session_key: string;
  message_id: string | null;
  msg_idx?: string;
  direction: "in" | "out";
  sender: { id: string; name: string; avatar?: string; role?: string };
  timestamp: number;
  segments: MsgSeg[];
  reply?: { message_id?: string; msg_idx?: string; text?: string; user_name?: string };
  recalled: boolean;
  can_recall: boolean;
  forward: boolean;
  forward_id?: string;
  chat_record: boolean;
  media_expired: boolean;
  media: MediaRef[];
  revision: number;
}
```

### MsgSeg

```ts
type MsgSeg =
  | { type: "text"; text: string }
  | { type: "mention"; user_id: string; name: string }
  | { type: "reply"; message_id?: string; text?: string; user_name?: string }
  | { type: "image"; src: string; thumb?: string; width?: number; height?: number }
  | { type: "video" | "voice" | "file"; src: string; name?: string; size?: number }
  | { type: "face"; text: string }
  | { type: "forward"; id?: string; count?: number };

interface MediaRef {
  type: "image" | "video" | "voice" | "file";
  src: string;
  name?: string;
  size?: number;
  thumb?: string;
  width?: number;
  height?: number;
}
```

### 4.1 存储与响应规则

- 新历史 payload 写入有序 `segments`，同时保留现有 `text/media/reply/mentions/forward` 字段，服务于现有消费者和回滚版本；收发两条记录链路都要覆盖。
- 旧历史文件不批量重写；由 Backend-History 在读取边界将旧字段转换为新版响应。旧记录按“引用、提及、文本、媒体、转发摘要”展示，不能恢复的图文交错顺序不伪造。
- HTTP 与 WS 调用同一消息序列化函数。前端只消费统一类型；旧路由响应原有字段继续保留，新增字段不得改变原有字段含义。
- 后端内部的媒体类型在边界规范为 `voice`，不用参考项目的 `record/audio`；`timestamp`、`last_time` 统一为 Unix 秒，`revision` 为不透明递增游标，不当成时间。
- `session_key` 由后端生成和返回，前端不拆字符串反推身份；请求仍显式传 platform/bot_id/kind/target_id。后端须使用无歧义编码，不能靠未转义的冒号拼接任意 ID。
- `segments` 为内容展示来源，`media` 为附件索引，不能重复渲染。过期媒体显示失效状态，不反复下载；转发内容继续通过现有转发详情接口读取。
- `Session.note` 本次不提供编辑；`message_count` 为保留期内的历史记录数。无活动记录的在线群/私聊也能进入列表，时间为 0、预览为空。

## 5. BotOps 方案

参考 gsuid_hub 的 `SessionManagementPage` + `session-chat`：

- 会话列表分页（30/页）、搜索、Bot/群/私聊筛选、置顶；
- 消息分页（20/页），滚到顶部 60px 自动补史；
- 补史前记录 `scrollHeight/scrollTop`，`useLayoutEffect` 按高度差补位；
- 离底 80px 内才跟随新消息，否则只提示“有新消息”；
- 消息稳定 key + WS/库去重；
- 右键菜单：引用、@、复制、查看原始消息；
- 输入框：文本/图片/视频/语音/文件、引用、@ 成员、发送失败原文；
- 群管理：成员、禁言、踢人、撤回、退群、全员禁言；
- WebSocket 断线重连。

### 5.1 分页与实时同步契约

- 现有 `/botops/messages` 已有 before_id/after_id/has_more/next_before/cursor，`/botops/changes` 已有增量查询；优先复用，前端默认每页 20 条，不再新建平行分页接口。保留现有 `group_id` 参数语义，统一由 API 封装传递。
- 拟新增 `GET /botops/sessions?platform=&bot_id=&kind=&q=&limit=30&cursor=`，响应 `{items: Session[], total: number, has_more: boolean, next_cursor: string|null}`；筛选和搜索在服务端分页前执行。
- 会话排序为 pinned 降序、last_time 降序、key 升序。首次查询建立短期列表快照，cursor 绑定筛选和快照位置；活动更新只更新已加载项，用户刷新后重新排序。失效 cursor 返回 409 并要求从第一页重载，避免实时排序导致漏项。
- 消息接口沿用现有降序返回，渲染前转为升序；历史翻页只用 next_before，不拿 revision 充当消息 ID。
- 首次先拉消息页并取得 cursor，再以该 cursor 订阅 WS，复用服务端“先订阅再补变化”的机制；断线后携带最后成功合并的 revision 重新订阅。
- 保留现有 `subscribe/unsubscribe`、`batch/subscribed/activity/resync/ping/pong` 及 batch 的 reset 语义。batch 带会话身份和 version；客户端按当前订阅版本拒绝旧帧。
- 消息合并键为会话身份 + id；同一 id 仅接受较新的 revision，保证撤回等更新能覆盖旧内容。HTTP 补史返回的旧版本不得覆盖 WS 新版本。
- reset/resync 时不推进到未完整应用的游标；通过 changes 分页补齐，无法补齐时重载当前会话。超过保留期的游标失效处理和错误帧需在接口附件中明确。
- 切换会话先取消旧 HTTP、注销旧订阅；单连接重连采用带随机抖动的退避，最长间隔 30 秒；鉴权失效停止重连。提供连接状态和手动重试。
- 同一会话仅允许一个补史请求在途；异步图片加载通过尺寸占位和可见消息锚点修正，不能仅依赖一次 scrollHeight 差。长列表限制 DOM 数量，同时保留锚点及已加载游标。

### 5.2 发送与平台能力

- 第一版与 gsuid_hub 对齐：支持普通文件发送（平台具备 `Capability.FILE` 时），支持合并转发展示与详情；**不提供“发送合并转发”**。
- 普通文件发送需要补齐 `/botops/send` 契约、历史记录和输入框入口；平台不具备文件能力时禁用入口并说明原因，不以参考项目有按钮作为已支持依据。
- 合并转发只做展示与展开，不构造转发消息发送；OneBot 的 `FORWARD_SEND` 能力保留给插件/命令，不接控制台。不得将“展示合并转发”算成“发送合并转发”验收通过。
- 保留失败草稿和附件；只有确定失败才提供手动重试，结果未知先确认历史。没有 message_id 的消息禁用引用/撤回等依赖该 ID 的动作。
- 禁言、踢人、退群、全员禁言及撤回按平台能力、Bot 在线状态和当前权限展示状态；后端仍负责最终校验，禁止仅靠前端隐藏按钮控制权限。

## 6. 统计

统计表放 `fxbot.db`，不另建统计库：

```sql
stats_event(
  id, event_key, correlation_id, ts, platform, bot_id, kind, target_id,
  direction, event_type, route, plugin, command,
  user_id, message_id, media_type, text_len,
  success, error, latency_ms
)

stats_daily(
  day, platform, bot_id, kind, target_id,
  direction, route, plugin,
  count, success, failed, denied,
  text_count, image_count, video_count, voice_count, file_count,
  active_users
)

model_usage(
  id, call_id, task_name, ts, tenant, provider, model,
  input_tokens, output_tokens,
  cache_read_tokens, cache_write_tokens,
  latency_ms, success, error
)
```

采集点：

- Router 入口：接收消息、来源、媒体、长度；
- Router 结果：handled/denied/failed、route/plugin；
- Send recorder：发送、目标、媒体、成功/失败、耗时；
- Chat trace：provider/model/tokens/cache/latency；
- 群事件：入群/退群/撤回/禁言；
- WS：连接/重连/错误。

Dashboard/统计页用 gsuid 的图表、卡片、表格重做；原始事件短保留，日聚合长保留。

### 6.1 统计口径与落库

上述为逻辑字段清单，不是可直接执行的 DDL。Backend-Stats 在开工前补齐字段类型、默认值、唯一约束、查询索引及升级版本。

- 时间存 UTC，日桶按 Asia/Shanghai；消息接收、路由结果、发送、群事件、WS 事件分别统计，不能把同一消息的多个生命周期事件相加作为消息量。
- 发送量定义为成功的逻辑发送操作数；失败尝试单列，多附件发送仍计一次逻辑发送。模型调用按实际上游尝试统计，重试/fallback 分别计数，不等同于用户请求数。
- event_key 在事件源生成并唯一约束，correlation_id 关联同一次业务处理；model_usage 的 call_id 唯一。同一事件重复入队、刷新、重启恢复不能重复累加。
- stats_daily 唯一维度为 day/platform/bot_id/kind/target_id/direction/route/plugin；可选维度统一为空字符串，避免 NULL 破坏唯一约束。按 event_type 明确哪些事件进入哪个指标。
- 日聚合使用持久化处理水位，与桶更新在同一事务提交；支持幂等重放和当日重算。事件清理必须晚于聚合完成。
- active_users 仅统计入站消息的不同 user_id；增加日用户去重表，保留 day/platform/bot_id/kind/target_id/user_id 及必要归属维度。跨会话/插件汇总重新去重，不能求和各桶 active_users。
- stats_event 保留 90 天以支持消息看板近 60 天命令日历/排行及月度活跃对比；model_usage 明细保留 30 天，日聚合及日用户去重数据保留 365 天；每天分批清理。原始事件不保存消息正文、密钥和完整上游异常响应。
- 不在 Router、发送或模型调用主链路同步执行统计 SQL；由有界队列批量写入，退出时限时排空。队列满或存储失败不阻断业务，但必须记录丢弃/失败数并在统计页显示缺口，不能默默伪装完整。
- 模型 token 不可得时存 NULL、显示“未提供”，不填 0；分钟调用统计已有 `model_task_usage`，新增明细须覆盖非 chat 的模型任务，不能只从 Chat trace 采集。

### 6.2 旧统计迁移与切换

- 当前发送统计源为 `data/system/status_message_cache.json`，已有模型统计表为 `model_task_usage`；新表与这两份数据的对应关系必须列入迁移附件。
- 明确映射：`status_message_cache.json` 的 history 日汇总及 date/bots 当日累计导入 `stats_daily` 的发送量，缺失 platform/route/plugin 使用“历史未区分”桶。`model_task_usage` 是带 request_count/failure_count/success_duration 的分钟聚合，保留原表，查询按切换点与新明细分段合并；不导入单次调用表，不展开伪造 call_id/时间/耗时，缺失 token 为 NULL。
- 一次性导入旧发送日汇总，记录源哈希和导入版本；旧数据没有的 platform、route、plugin 等维度使用明确的“历史未区分”桶，不猜测归属，不伪造逐事件明细。
- 原有 model_task_usage 保留查询能力；旧调用量与新明细按切换时间分段组合，不能把同一时期两条采集链相加。旧数据没有 token 的部分显示未知。
- 停写旧采集前先排空旧统计并保存最终快照，在事务中记录切换点；当日先导入旧累计值，再叠加切换后的事件，避免归零或重复。
- 新旧口径无法等价的地方在 UI 标注范围和切换日期。迁移失败保持旧统计读取，阻止正式切换，不能展示空表冒充“无数据”。
- 回滚窗口内保留旧源文件、旧表及统计采集入口；前滚时重新确认水位，导入任务重复执行不得重复计数。

## 7. 数据库页

参考 gsuid_hub `DatabasePage`：

- 数据库选择：`fxbot.db` + 插件显式注册的库；
- 当前没有插件库；A-Memorix `metadata.db` 不是插件库，禁止展示/修改；
- `history.db`、`logs.db` 不展示；
- 表列表、表结构、分页、搜索、筛选、排序；
- 行新增/编辑/删除；
- CSV 导入/导出；
- 写前自动备份、写操作审计、敏感字段打码；
- 不提供裸 SQL 控制台、不提供 DDL。

### 7.1 数据与写入边界

写入策略采用方案 A：数据库页不是万能 SQL 编辑器。

- 系统表、schema/版本表、统计内部表、审计表、无稳定主键的表默认只读；
- 业务表逐表登记可读/新增/编辑/删除/导入权限，写操作调用所属领域服务的校验和提交逻辑；
- 插件库必须由插件显式注册表/字段权限和写入处理器；未登记表只读；
- 第一版不提供数据库页一键恢复；写前备份用于维护模式手工回滚，流程为停服务、保存当前库、恢复快照、完整性检查、记录恢复后的业务写入；
- 后端以注册的 database_id 解析真实路径，请求不接受任意文件路径；表名、列名、筛选操作符和排序均由后端元数据白名单校验，值使用参数绑定。
- `fxbot.db` 业务表需逐表登记读/新增/编辑/删除/导入权限。schema 版本、统计内部表、审计记录等系统维护表只读；无稳定主键的表只读；未登记表不自动开放写入。
- 业务写入调用所属服务的校验和提交逻辑。例如会员群记录修改后必须执行现有 membership_guard 失效处理；不能以通用 SQL 绕过领域规则。没有写入服务契约的表先补齐契约再开放编辑。
- 插件注册项包含稳定 ID、固定路径、展示名、表/字段权限、主键、校验器及提交后处理；没有插件注册时只显示 FxBot 核心库，不自动扫描磁盘。
- 敏感字段默认不返回原值，CSV 也使用同样的脱敏规则；更新只提交显式修改字段，脱敏占位符不得写回。敏感值变更须有独立输入和明确清除语义。
- 行更新/删除携带原行版本或快照摘要，冲突返回 409；复合主键完整传递。分页默认 50、最多 200，排序追加主键保证稳定，筛选和搜索由后端先执行。
- 写前备份使用 SQLite 在线备份机制生成一致快照，不能直接复制正在写入的单个 db 文件；备份失败则拒绝写入。备份放运行数据目录，仅成功返回备份 ID，不暴露路径或下载凭证。
- 每次行操作或整次 CSV 导入作为一个写入任务，只备份一次。审计记录操作者、库/表、脱敏主键、操作、字段名、时间、结果、备份 ID；不记录密钥原值。审计不可由数据库页删除。
- CSV 为 UTF-8，导入上限 10 MB/10000 行；先预检列名、类型、必填项和权限，返回逐行错误，再明确提交；任一行失败整批回滚，不默认覆盖现有主键。
- CSV 导出处理电子表格公式注入，导入前端预览需说明该转义规则；导入取消、重复提交和失败重试有明确任务状态，不能产生半批数据。
- 写任务保留最近 20 份备份；恢复只在维护模式进行，先停服务、保存当前库，再恢复快照并检查完整性，运行中不直接覆盖数据库文件。

拟新增数据库 API 前缀 `/fxbot/database`：库/表元数据、分页行读取、行 CRUD、CSV 预检/提交/导出及写任务结果。完整请求、主键编码和响应形状由 Backend-DB 写入接口附件，Database-UI 按冻结契约实现。

## 8. 数据库现状（已完成）

以下为既有迁移记录，不是此次控制台任务要重复执行的步骤。行数和体积是当时快照；上线前记录实际迁移版本及备份，不按这些数字重新清理数据库。

- `bot_ops.db`、`qq_groups.db` 已合并进 `fxbot.db`：
  - `botops_targets` 995 行；
  - `qq_groups` 639 行；
- 旧 `nonebot_plugin_uninfo_*` 已迁移到 `session_*` 并删除；
- `group_analysis_reports`、`group_analysis_batches`、`group_analysis_incremental_states` 已删除；
- 群聊日报停止落库和图片归档，仍正常生成并发送；
- `fxbot.db`：111 MB -> 18.5 MB；
- 旧文件保留为 `.migrated` 和备份目录；
- `history.db`、`logs.db`、A-Memorix `metadata.db` 未动。

## 9. 多 Agent 分工

### 9.1 总体规则

- 先由 Coordinator 冻结数据模型、API 形状、目录结构和共享类型；
- 每个 Agent 只改自己负责的目录/文件，禁止修改共享文件；
- 共享文件由 Coordinator 统一修改：
  - `web/package.json`
  - `web/vite.config.ts`
  - `web/src/main.tsx`
  - `web/src/App.tsx`
  - `web/src/router/*`
  - `web/src/lib/api/client.ts`
  - `web/src/lib/types/*`
- Agent 不 commit、不 push；Coordinator 统一集成、构建、提交；
- 每个 Agent 交付时报告：文件清单、已实现功能、依赖接口、已知风险、测试结果；
- 页面 Agent 只负责页面和对应 `lib/api/<domain>.ts`，路由由 Coordinator 统一注册；
- 如需临时 worktree 隔离，只做短期隔离，最终合回 `master`，不建长期分支。

### 9.2 Agent 清单

| Agent | 负责范围 | 主要文件 | 依赖 |
|---|---|---|---|
| Coordinator（主） | 契约、壳、路由、共享类型、集成、构建、最终提交 | `web` 根、`App.tsx`、`router`、`lib/api/client.ts`、`lib/types` | 无 |
| Backend-History | 历史模型、segments、BotOps 分页/WS | `core/history.py`、`core/history_db.py`、`console/routes/botops.py`、相关测试 | 契约 |
| Backend-Stats | 统计表/采集/聚合/迁移 | `console/routes/stats.py`、统计服务、相关测试；采集钩子由 Coordinator 集成 | 契约 + 历史/发送钩子 |
| Backend-DB | 数据库页后端、注册、备份、审计 | `console/routes/database.py`、相关测试 | 契约 |
| Backend-AI | 知识库真实存储/检索、Provider 密钥脱敏、会员通知逐项结果 | `console/routes/personas.py`、`ai_providers.py`、`membership.py`、知识库服务及相关测试 | 契约；跨域接入由 Coordinator 协调 |
| Shell | 布局、共享控件、主题、导航、登录组件 | `components/ui`、`components/layout`、`components/config`、`contexts/ThemeContext.tsx`、`pages/Login`、`styles` | 契约；AuthContext 接口由 Coordinator 提供 |
| BotOps | 会话/消息/发送/群管理/session-chat | `components/session-chat`、`pages/BotOps`、`lib/api/botops.ts` | Shell + Backend-History |
| Ops | 适配器、插件配置、权限、日志 | `pages/Adapters`、`Config`、`Permissions`、`Logs`、对应 API | Shell |
| Stats-UI | Dashboard、消息统计、缓存页 | `pages/Dashboard`、`Stats`、`Cache`、对应 API | Shell + Backend-Stats |
| AI-Config | Provider、人格、对话设置、ChatReply | `pages/Providers`、`Personas`、`ChatSettings`、`ChatReply`、对应 API | Shell |
| Memory-UI | 学习、Amemorix | `pages/Learning`、`Amemorix`、对应 API | Shell |
| Account-UI | LocalChat、会员 | `pages/LocalChat`、`Membership`、对应 API | Shell |
| Database-UI | 数据库页 | `pages/Database`、`lib/api/database.ts` | Shell + Backend-DB |
| QA | 构建、类型检查、接口冒烟、关键路径 | 只读 + 测试报告 | 所有页面完成 |

### 9.3 各 Agent 交付标准

#### Coordinator

- 冻结 `Session/Message/MsgSeg` 类型；
- 建 `web` 脚手架、Vite、Tailwind、shadcn；
- 定路由表和页面路径；
- 建 `lib/api/client.ts`：base `/fxbot`、Bearer Token、401 清理；
- 集成所有 Agent 产出，跑 `tsc` / `npm run build`；
- 处理冲突、修集成错误；
- 最终切换 `/fxbot` 并保留回滚点。
- 独占 `contexts/AuthContext.tsx`、`server.py`、后端路由装配、平台能力接入及跨域采集钩子；修改 `pyproject.toml`、`.dockerignore` 和部署说明。
- 各后端负责人提供新路由及采集函数，涉及同一文件的接入由 Coordinator 顺序集成，不让两个 Agent 同时修改历史/Router/发送入口。

#### Backend-History

- 历史 payload 增加 `segments`，保留旧字段；
- 新增会话分页，按第 5.1 节落实快照游标和筛选；
- 复用现有消息分页、changes 和 WS，增加统一序列化及旧历史读取转换；
- 补齐普通文件发送契约；合并转发只做展示/详情，不做发送能力；
- 收发记录器写入 segments；
- 测试通过，旧接口不破坏。

#### Backend-Stats

- `stats_event` / `stats_daily` / `model_usage` 表和采集；
- 统计去重、水位、旧数据导入、保留清理和错误可观测性；
- Dashboard/Stats 所需聚合接口；
- 测试通过。

#### Backend-DB

- 数据库页后端：
  - 注册表：`fxbot.db` + 插件显式注册库；
  - 表/结构/分页/搜索/CRUD/CSV；
  - 方案 A 的逐表权限和领域服务校验；
  - 备份、审计、敏感字段打码；
  - 禁止 A-Memorix、history、logs、未注册库；
- 测试通过。

#### Shell

- gsuid_hub 的 layout/sidebar/theme/shadcn；
- 登录与改密组件接入 Coordinator 提供的 AuthContext；
- 提供 18 页对应的中文导航声明，由 Coordinator 注册路由；
- 中文导航；
- 构建通过。

#### Backend-AI

- 人格知识库现有接口均为 501，按接口附件补齐按人格隔离的存储、统计、导入、清空及真实对话检索；不得只实现 UI 或存储而不检索。
- Provider 列表移除原始 api_key，保留 has_api_key，省略密钥的编辑保留原值。
- 会员批量通知保留 sent/failed 并增加逐项 items；结果未知不自动重投。
- 与 Coordinator 明确所需领域文件的所有权，交付真实接口及风险。

#### BotOps

- 会话分页、搜索、置顶；
- 消息 20/页、滚顶自动补史、高度差锚点、贴底跟随、新消息提示；
- 稳定 key、WS/库去重；
- 文本/@/引用/图片/视频/语音/文件；合并转发展示与详情，发送按第 5.2 节能力表开放；
- 发送、引用、@、媒体、失败原文；
- 群成员、禁言、踢人、撤回、退群、全员禁言；
- WS 重连；
- 无占位。

#### Ops

- 适配器配置完整读写；
- 插件动态配置 tabs/表单/保存/热加载；
- 权限等级/黑名单/JSON；
- 日志实时/历史/级别/关键字/时间/来源；
- 无占位。

#### Stats-UI

- Dashboard：运行状态、会员、消息趋势、发送明细；
- 统计：今日/趋势/Bot 明细/模型用量/插件使用；
- 缓存：内存、缓存域、键、TTL、命中率、清理；
- 图表/卡片/表格用 gsuid 风格；
- 无占位。

#### AI-Config

- Provider 增删改、密钥、能力、超时、默认模型、联网搜索、fallback；
- 人格增删改、知识库；
- 对话设置分类表单/保存；
- ChatReply 会话设置/Planner/门控/Trace/思考过程；
- 无占位。

#### Memory-UI

- 学习：表达/黑话/表情/学习/使用/过滤；
- Amemorix：查询/图片/记忆流/导入导出/检修/批量修正/抹除；
- 无占位。

#### Account-UI

- LocalChat：人格/模型/昵称/新建/清空/流式/停止/历史；停止须调用现有服务端停止接口，不能只取消浏览器读取；
- 会员：群到期/续费码/新增编辑/快速续费/批量通知；
- 无占位。

#### Database-UI

- 数据库/表选择；
- 表结构、分页、搜索、筛选、排序；
- 行 CRUD、CSV 导入导出；
- 写前备份、审计提示、敏感字段打码；
- 不出现 A-Memorix/history/logs。

#### QA

- `npm run build`、`tsc`；
- Backend 单元测试；
- 登录、BotOps 收发/翻历史/引用/媒体、日志、配置保存、权限、统计、数据库 CRUD；
- 输出阻塞问题清单，不直接改代码。

### 9.4 并行顺序

```text
阶段 A  Coordinator：功能对照、API 附件、目录/类型、脚手架
        出口：共享契约和文件所有权无待决冲突

阶段 B  Backend-History / Backend-Stats / Backend-DB / Shell
        出口：历史/统计/数据库契约接入完成，壳和共享组件可集成
        （受 4 并发上限影响，B 可拆成 B1/B2 两批，不改变出口条件）
        Backend-AI 在 B2 执行；知识库/Provider/会员相关页面需等其接口就绪

阶段 C  BotOps / Ops / AI-Config
        出口：实时同步和运维、AI 配置关键路径完成

阶段 D  Stats-UI / Memory-UI / Account-UI
        出口：统计、学习、Amemorix、LocalChat、会员完成

阶段 E  Database-UI；其余空位按领域修复和集成
        出口：18 页全部可验收，没有假数据或缺失接口

阶段 F  QA + 领域负责人修复；Coordinator 执行部署和回滚演练
        出口：验收矩阵通过后切换 /fxbot
```

这些是逻辑角色，不要求同时启动。按当前最多 4 个并发 Agent（含 Coordinator）执行，每批最多 3 个子 Agent；实际额度变化时调整批次，不减少验收项。不承诺固定工期，每个阶段以出口条件推进，预估工期在契约冻结后更新。

### 9.5 冲突控制

- 文件所有权按 9.2 表执行；
- 页面 Agent 不碰 `App.tsx`、路由、`package.json`、`lib/api/client.ts`；
- 需要新依赖/新路由，向 Coordinator 提出，由 Coordinator 统一加；
- 同一文件不允许两个 Agent 同时改；
- `components/ui`、`components/config`、布局及全局样式唯一负责人为 Shell；页面 Agent 提交组件需求，不自行复制或修改共享文件。Shell 交付后如需交接，先由 Coordinator 更新所有权记录；
- 集成时按“壳 → 后端 → BotOps → 页面 → QA”的顺序推进，避免反复覆盖。

### 9.6 页面到 Agent 映射

```text
Login / Layout / Theme              -> Shell
Router / AuthContext / API client    -> Coordinator
Dashboard / Stats / Cache            -> Stats-UI
Adapters / Config / Permissions      -> Ops
Logs                                 -> Ops
BotOps                               -> BotOps
Providers / Personas                 -> AI-Config
ChatSettings / ChatReply             -> AI-Config
Learning / Amemorix                  -> Memory-UI
LocalChat / Membership               -> Account-UI
Database                             -> Database-UI
```

## 10. 验收标准

- 18 个页面全部真实接入，无占位；
- BotOps 收发、翻历史、引用、媒体、WS、群管理可用；
- 适配器、插件配置、权限、日志、Provider、人格、对话设置可读写；
- ChatReply、学习、Amemorix、LocalChat、会员、统计、缓存、数据库主流程可用；
- 中文单语言；
- `npm run build`、TypeScript 检查通过；
- 当前目录仅交付 React；历史版本恢复使用完整 Git 发布版本，不提供旧 Vue 运行入口。

### 10.1 功能验收矩阵

各项在真实 FxBot 后端执行，记录版本、操作、预期、实际结果和必要截图；失败项由原负责人修复。没有真实平台权限的动作不得记为通过，需列出待验证环境并阻止对应功能正式验收。

| 页面/领域 | 必须覆盖的验收 |
|---|---|
| 登录 | 密码正确/错误、已有 Token、链接 Token 清理、首次改密提示、改密轮换、过期退出、普通 403 保留登录 |
| Dashboard | 在线/离线 Bot、会员摘要、趋势与统计页同口径、发送明细、空数据和接口失败 |
| 适配器 | OneBot/QQ 账号新增编辑删除、开关、必填校验、密钥不误覆盖、保存后实际生效状态 |
| BotOps | 新旧历史均可展示；补史无漏重；撤回更新；快速切会话不串消息；断网补偿；引用/@/图片/视频/语音/普通文件；合并转发展示与详情；失败草稿；群操作及能力不足；合并转发发送不在本期验收 |
| 插件配置 | 实际插件 schema 的嵌套/列表/可选字段、保存校验、热加载成功/失败、未保存离开提示 |
| 权限 | 全局/插件/命令等级、场景、黑名单、JSON 错误；保存后真实命令执行效果 |
| 日志 | 历史分页、全部筛选、实时 SSE、重连/退出清理、历史与实时边界不漏重 |
| 统计 | 旧数据连续、切换当天不重复、跨日、失败尝试、媒体口径、活跃用户跨群去重、未知 token、重复导入和采集故障提示 |
| 缓存 | 域与键分页、TTL/命中率/内存真实来源、无指标时明确显示未知、清理后实际失效 |
| Provider | CRUD、密钥保留/更换、默认模型、能力、超时、联网搜索、fallback 实际调用 |
| 人格 | CRUD、身份/特征/风格、知识库关联及错误输入 |
| 对话设置 | 完整参数覆盖、分类表单、保存校验及热加载结果 |
| ChatReply | 会话隔离、Planner/门控设置、Trace 分页与详情、思考内容展示、空结果 |
| 学习 | 表达/黑话/表情、会话隔离、过滤、使用、文本学习及失败提示 |
| Amemorix | 查询/图片/记忆流、导入导出、检修、批量修正、抹除确认和最终任务结果 |
| LocalChat | 人格/模型切换、新建/清空/历史、流式拆包、服务端停止、错误后重发、退出页面释放请求 |
| 会员 | 群组 CRUD、到期时间、续费码、快速续费、批量通知逐项结果及缓存失效 |
| 数据库 | 注册范围、主键/复合主键、服务端筛选排序、并发冲突、CRUD 后业务生效、备份失败拒写、CSV 预检/事务/打码、审计 |

### 10.2 视觉和工程验收

- 以参考项目的 layout、PinnedPage、SessionManagementPage、DatabasePage 为基准，保留截图对照，不仅凭“用了 shadcn”判定风格一致。
- 桌面 1440px 和窄屏 390px 检查：导航、标题、工具栏、表格、弹窗、消息区；无页面级横向溢出，复杂表格可在自身区域横向滚动。
- 四种主题分别检查亮/暗模式的对比度、遮罩、菜单层级和背景；主题刷新后保留，关闭背景特效不影响功能。
- 列表和表单都有加载、空、错误、成功状态；网络错误不伪装空数据。危险操作显示实际目标并二次确认。
- 复用/迁移旧前端行为测试，新增实时同步、历史转换、统计迁移、数据库边界和关键页面测试；不能仅用源码字符串断言代替行为验证。
- 执行 npm 构建、TypeScript 检查及相关前后端测试，具体脚本由脚手架定义；验证安装包内包含 dist，且不含 web/node_modules。
- CI/发布检查至少包含：`npm ci`、`npm run build`、TypeScript 检查、dist 存在、node_modules 不入包、后端相关测试通过。
- 冷启动正式服务后验证 `/fxbot`、`/fxbot/`、静态资源、登录、WS、SSE、LocalChat 流式和刷新访问；不能只在 Vite 开发服务器验收。

### 10.3 产物、上线与回滚

1. **目录定稿**：按用户要求直接废弃旧 Vue，React 源码、依赖清单和产物统一位于 `console/web`；不保留新旧双目录或基于文件存在性的自动回退。
2. **构建交付**：在 `console/web` 安装依赖并构建，产物落 `web/dist`；正式服务固定挂载该目录。Dockerfile 只复制 src，不执行前端构建，发布需包含最新 dist；node_modules 从 Docker 和 Python 包排除。
3. **发布**：资源 base 固定 `/fxbot/`，API 仍为 `/fxbot`，开发服务资源 base 为 `/`。后端和 React 产物作为同一发布版本交付，不维护临时预览 URL。
4. **数据保护**：备份业务库，保留历史消息和统计源；前端目录替换不清理业务数据。数据库写任务在业务事务内持久化结果、缓存失效目标及脱敏审计凭据，独立审计库保存副本。
5. **历史恢复**：如需退回历史发布，通过 Git 取回完整发布版本并先确认数据库兼容性；当前源码不保留旧 Vue 运行入口。不得通过整库恢复覆盖发布后实际产生的消息、续费等业务记录。

## 11. 风险与待定

- gsuid_hub 的 UI 组件存在语言、主题、API 和消息协议依赖，迁移必须完整解除这些依赖；第 2.1 节复用清单是范围边界。
- 18 页的功能对照、完整接口示例、普通文件发送能力表、合并转发展示/详情范围、数据库逐表读写权限属于阶段 A 必须完成的附件；未完成不得启动对应页面实现。
- 日志重连游标、历史保留期及模型任务采集覆盖范围以当前源码核查结果为准，发现协议不足先由后端明确补齐方案，不交给页面猜测。
- 当前没有插件库实例；注册机制需要用临时测试库验证拒绝未注册库、复合主键、提交后处理和备份失败，不依赖未来插件来证明可用。
- 数据库页采用方案 A：部分系统表/无主键表只读，业务表走领域服务校验；不是任意 SQL 编辑器，验收不能按“所有表都能通用 CRUD”判定。
- 第一版普通文件发送按 `Capability.FILE` 开放；合并转发只展示/详情，不提供发送，验收矩阵已按此拆分。
- 阶段 A 已有脚手架和修订契约，用户报告类型检查、构建和认证边界测试通过；完整 test_console 仍有 3 个失败，归因尚未独立核验。本轮后续修订未重跑检查。现有领域类型逐项迁移核对及契约确认仍需按接口附件出口清单完成，不能把工程检查通过当成全部功能已验收。
- 统计允许故障时不阻断主业务，意味着不能宣称审计级零丢失；页面必须能区分正常零值、旧数据维度缺失和采集缺口。
- 本文规定验收工作，并不代表已执行或已通过。数据库第 8 节也是历史记录，正式实施时须记录当前环境和真实验证结果。
