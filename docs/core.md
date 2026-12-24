# 核心功能

`fxbot.core` 位于 `src/fxbot/core/`，只依赖标准库，导入时不注册入口、建立连接或启动后台任务。
平台协议放在 `src/fxbot/platforms/`，核心只保留平台无关契约，业务通过核心事件和客户端接口处理消息。

## 目录结构

```text
src/fxbot/
  __main__.py       模块启动入口
  bootstrap.py      应用装配
  core/             标准库核心：事件、路由、插件与生命周期
  platforms/        独立平台协议编解码与客户端
  runtime/          网络服务、协议连接与命令行
  chat/             AI 与记忆
  config/           业务配置
  console/          控制台后端及 web 前端
  db/               数据模型
  membership/       会员
  permission/       权限
  plugins/          自动发现的业务插件与声明
  resources/        公共资源
  utils/            通用工具
tests/              测试
scripts/            数据与开发工具
docs/               核心、插件与启动文档
data/               运行数据（不入库）
```

## 消息入口

OneBot V11 使用 `parse_event(payload, bot_id=...)` 解析平台消息段数组或显式 CQ 字符串。
`bot_id` 来自已确定身份的连接，必须与事件中的 `self_id` 一致。
解析器复制消息数据，保留原始消息、提及、引用 ID、时间和发送者角色；不查询引用内容。
群消息处理文本可以去掉首尾直接相邻的自身提及，原始消息不变；不推断昵称唤醒或被引用者身份。

V11 已识别入退群、撤回、群角色变更等通知，并规范化为独立的核心事件类型，不作为普通消息处理。
CQ 输入只解码一层转义，不把解码后的普通文本重新解释为可执行消息段；请求和匿名身份仍明确拒绝。
未知入站段保留为 `onebot11:<type>`，但不能直接发送；出站消息仅编码明确支持的段。
文本始终使用消息数组发送，不能把用户文本中的 CQ 标记当成可执行段。

## 路由规则

QQ 官方消息使用独立的 platforms/qq 实现，通过 POST /qq/webhook 或主动 WebSocket 收取事件，
不经过 OneBot 的 echo 动作代理。AppID 及 secret 独立来自项目运行配置 `qq_bots`。
Webhook 默认按原始请求字节执行 Ed25519 验签，不增加 300 秒窗口、
1 MiB 请求体限制或握手随机串内容限制。`verify_webhook=false` 可关闭验签，生产应保持开启。
每个账号拥有独立 HTTP 客户端；验签、解析通过后逐事件启动任务，不增加额外的去重。
回调返回空的 HTTP 200，表示已接收，不表示业务执行成功，更不等于持久化交付。

QQ 群使用 group_openid/member_openid，C2C 使用 user_openid；频道用 channel 会话，
频道私信使用 private:dms/频道私信guild_id/用户ID 的独立目标，不能与 C2C 混用。
原始消息中的真实提及 ID 保留，处理消息中的自身提及规范化为当前 Bot 身份。
频道首次处理时查询真实 Bot 用户 ID，查询失败不猜测身份，不分发当前事件。
频道引用在分发前查询正文，回复 Bot 的消息标记为 to_me；查询结果缓存于事件，插件读取时不重复请求。
Webhook 模式下控制台的 qq 账号表示已有验签消息；WebSocket 模式在 READY、
或发送 Resume 后登记，断线立即注销，不代表探测过全部接口权限。

QQ API 使用独立缓存的 access token 和刷新锁；请求头为 QQBot token 与 X-Union-Appid。
被动回复优先使用当前事件的 msg_id；后台发送（如 gscore 下行）可用 qq:passive 段显式传入触发消息 ID，
按目标和该 ID 单调递增 msg_seq，群/C2C 发送同时把它作为 event_id；失败也不复用序号。
支持事件被动回复的通知只传 event_id，不自动添加 msg_seq；未支持回复的事件直接报错，
主动消息须显式使用 QQ_API 或无当前事件的发送目标，不能借用通知 ID 绕过权限。
交互、机器人入群、成员入群和新增好友支持 event_id 回复；其他通知不借用 event_id。
时间字段按协议模型解析；核心时间统一带时区，原始字段保留在 qq_data。
401 会刷新凭证并重发一次（包含写请求）；其他业务失败不自动重发。
重复高级段取最后一段；高级格式优先于媒体，媒体按协议类型顺序选择，不增加组合限制。
上传请求不限制请求体写入时间，只限制等待响应的 30 秒，避免大文件被普通动作超时截断。
平台不支持的能力抛 UnsupportedCapability，不用 OpenID 构造 QQ 号头像或套用 OneBot 动作。
关闭先取消事件处理并等待清理，再关闭独占 HTTP 客户端并注销 Bot。
Webhook 与 WebSocket 使用同一 QQEventStream、核心事件和 QQClient，传输边界不互相继承或猜测。

WebSocket 配置 mode=websocket 后，客户端从 /gateway/bot 获取地址与 SessionStartLimit。
Hello 提供毫秒心跳周期，Identify 使用 QQBot token、明确 intents 和 shard；
Ready 保存 session_id、用户 ID 与序号。未建立会话前不分发消息。
断线后优先 Resume。官方可能先回放遗漏消息，最后才发送 RESUMED，状态机支持此顺序。
心跳和 Resume 都使用最新收到的 Dispatch 序号，不等待业务处理完成。
心跳为独立任务，ACK 仅记录，不额外引入 ACK 超时。收到 opcode 9 时清空会话并重新 Identify。
连接/接收循环中的普通异常记录后固定等待 3 秒重连，不增加关闭码白名单或指数退避。
单条事件解析异常只告警并跳过，不退出接收循环。取消继续向上传播，关闭会等待心跳回收。
网关发现失败时记录日志并结束该网关启动任务；HTTP 资源由账号连接所有者统一回收。
不增加本地 Identify 额度扣减和 5 秒串行限速；HTTP 业务调用不因网关重连自动重放。
同一网关重连复用 Bot 与 HTTP 客户端，被动回复 msg_seq 缓存跨重连保留。
Socket 断开只注销在线身份，不取消已接收的事件；整体关闭或配置重载才回收账号任务与 HTTP。
业务消息不因断线自动重做；接收序号不是事务或崩溃持久化交付保证。
明确配置 shard 时只连接该分片；不配置时按官方网关返回数量自动连接全部分片。
多分片共用一个账号客户端、HTTP 鉴权锁和事件流，每片独立维护 session 与最新接收序号。
某片断线且仍有其他在线片时不注销账号；全部片断线注销在线身份，但保留客户端和在途事件。
自动分片按网关返回的 max_concurrency 间隔启动。
关闭取消并等待网关与事件任务，重连等待可被取消，再关闭 HTTP 资源，不留下心跳任务。

普通群/C2C 及频道的 82 个平台入口由 QQActions 与 QQ_API 能力提供，返回原始 JSON。
协议模型使用 Pydantic 2，URL 构造使用 yarl；不引入外部运行时兼容层。
核心 MEMBER_MODERATION 仅包含成员禁言与踢人；完整 MODERATION 另含管理员、全群禁言和头衔，
QQ 不声明不具备的完整能力。现有群管理/入群验证已改用精确的成员管理能力。
好友、群成员、机器人变化、申请、交互和审核事件保留 qq_event_type 与独立副本 qq_data；
通知与消息一样逐条分发，不额外按事件 ID 或网关序列号合并。
分片上传使用独立预签名 PUT，不携带 QQBot 令牌，所有子任务在取消/失败时统一等待清理。
只有明确的 40093001 分片转存错误允许最多三次重报完成，间隔 5 秒；业务调用仅在 401 时重发一次。

- 预处理器按注册顺序执行，必须返回严格的 `True` 才放行。
- 命令大小写敏感，前缀由注册者显式写入命令词；命令与参数以空白分隔。
- 路由按优先级从小到大分组，同优先级并发执行；整组完成后才进入下一优先级。
  执行完成顺序不确定，诊断结果仍按注册顺序收集。
- 匹配后依次检查权限、响应规则，再执行处理器；没有权限函数表示公开，权限返回非 `True` 跳过该响应器。
  单个命令权限拒绝不等于全局门禁拒绝，后续公开路由仍可处理；全局门禁必须放在预处理器。
- `block=True` 阻止更低优先级路由，不取消或阻止同优先级响应器。
- `finish()` 可选发送消息并结束当前响应器的整个处理链，本身不改变阻断设置。
- 规则、权限、处理器或发送发生异常时记录服务器日志，不向用户发送内部异常；
  等待同组其他响应器结束后停止向更低优先级传播，不回滚已经发生的同级操作。
- 入站事件统一记录 INFO；响应器匹配并通过权限、规则后，执行前记录 SUCCESS 和响应器名称。
  此处 SUCCESS 表示已触发，不表示业务执行成功；插件内部进度日志仍由插件选择级别。
- 取消异常向上抛出；正常、拒绝、失败和取消路径都会恢复事件上下文。
- 注册表在分发开始时取快照，处理中新增的路由或准入检查只影响下一次分发。

## 使用方式

```python
from fxbot.core import Router, HandlerContext
from fxbot.platforms.onebot11 import OneBot11Client, parse_event

router = Router()


async def ping(context: HandlerContext) -> None:
    await context.finish("pong")


router.command("ping", "/ping", ping)
```

协议连接提供异步 `sender(action, params)` 后构造 `OneBot11Client(bot_id, sender)`，
将收到的协议数据交给 `parse_event`，再调用 `router.dispatch(client, event)`。
客户端只做动作和消息编码，连接鉴权、请求与响应关联、超时和断线清理由传输层负责。
网络传输位于 `src/fxbot/runtime/`，独立应用装配入口为 `src/fxbot/bootstrap.py`。
V11 反向 WebSocket 地址为 `/onebot/v11/ws`，只接收 Universal 连接，不使用 Bot 白名单。
OneBot V11/V12 的 `token` 缺省或为空串时不鉴权，填写后严格校验 Bearer 令牌；
不鉴权也必须校验连接身份、事件归属和重复连接。QQ 官方验签与凭证不受此开关影响。
V12 使用 `/onebot/v12/{platform}/{bot_id}/ws`，要求 `12.*` 子协议，事件和动作都明确携带实际平台身份。
动作通过 echo 关联响应，事件逐条启动独立任务并发分发；超时不自动重试。
事件不设固定并发上限和等待队列，逐事件独立处理；动作响应和心跳不等待业务槽位。
QQ Resume 使用最新接收序号，不维护业务完成回执或待提交前缀。
动作请求由 `ActionBroker` 独占管理，连接只组合请求代理、事件分发和传输关闭接口。
应用状态使用 `ApplicationState` 枚举，连接登记必须提供关闭函数；资源栈确保部分启动失败及
正常关闭时均释放所有已登记资源。清理失败在其余资源释放后向上抛出，不逐层吞掉异常。
并发停止等待同一次关闭操作，取消某个等待者不取消实际清理；关闭失败不会伪装成功。
受管任务通过 `Application.cancel(task)` 请求取消；取消请求幂等，调用方仍需等待任务退出。
事件和定时任务由应用持有，使用同一取消入口，避免再次取消正在执行的异步清理。
响应器分发拥有本组子任务，取消前等待子任务清理。临时断线不取消事件任务，应用整体关闭时统一回收；
QQ 账号配置重载时也会回收该账号的任务。写操作不因断线自动重放。
OneBot 关闭开始即通过 Application.retire 释放在线身份，允许同 ID 重连；
旧连接清理仍由应用持有直至 unregister 完成，旧连接的最终注销不会移除新连接。

调度器按名称保留执行槽位直到旧任务真正完成。任务重排、移除后重新添加或连续改配置时，
同名新任务必须等待旧执行及其清理结束；只执行最后保存的定义，不补跑错过的周期。
取消中的旧定义不会出现在公开任务列表中，但执行句柄仍由应用持有并等待回收。
独立入口已接入配置、数据库、原生调度、会员门禁与自助命令，并挂载基础控制台。
核心进程命令 `#重启`、`#关机`、`#更新` 由运行时直接注册，只接受 `system.superusers` 中的超级用户（平台用户 ID）；
重启和更新通过 SIGINT 优雅关闭，退出前用当前解释器重新执行 `-m fxbot`，关机只关闭不重拉。
`#拉黑 <命令> <目标>` 和 `#拉白 <命令> <目标>` 同样只接受超级用户，按单个命令维护用户黑名单：
目标可以 @ 在命令前后、回复目标消息，或填写 5 位以上的平台用户 ID；命令名可用显示名、
内部名或 `插件:命令`，重名时必须带插件前缀。配置写入 `permissions.json` 的
`sub_plugins.<插件>.commands.<命令>.blacklist.users`，只影响该命令，不扩大为整个插件；
`#拉白` 只把目标移出黑名单，不改变命令对其他成员的可用性。不经过权限配置的核心命名空间会被拒绝。
`#更新` 只做 `git pull --ff-only`。拉取确认成功后立即记录重启意图，再读取提交日志和尝试回复；
后续日志查询取消、回复失败或超时都不撤销重启。拉取失败不重启；git 缺失会反馈更新失败。
HEAD/log 查询限时 15 秒，拉取阶段整体限时 180 秒；超时或取消会终止并等待拥有的进程退出。
重启完成后由启动任务在目标 Bot 重新上线时补发一次通知。
原生路由权限通过 `Authorizer` 直接消费核心事件，旧运行链路不参与分发。
控制台的账户、Bot、会员、配置、权限、日志和缓存端点独立工作；未知 HTTP 错误统一返回通用响应。
日志缓冲和写线程显式启停，同时采集核心标准日志和业务 Loguru 日志。
AI 原生路由已接入应用；其余平台和旧插件尚未全部接入，当前不是完整独立应用验收状态。

## 聊天消息契约

`Event.occurred_at` 是协议边界校验后的带时区时间；聊天存储转换为 naive UTC。
语音段使用 `voice`，媒体引用通过 `bot.capabilities.require(Capability.MEDIA).resolve_media()` 解析；业务不读取 OneBot 文件字段。
引用正文使用 `QuotedMessage`，平台可选能力由 `Capability` 明确声明，不通过失败重试探测。
V11 文件上传必须显式注入 `file_uploader` 策略；标准客户端不假定远端与 FxBot 共享文件系统。

`ReplySender.send(Message | str)` 只负责交付，不提供 Matcher 生命周期或空的 finish()。
工具运行时持有明确的事件、客户端、发送器、权限服务和应用；Focus 与后台续话捕获真实目标，
不能根据派生会话字符串重新猜收件人。Focus 工具和回复保留原始权限服务，离线旧连接不能继续使用。

`chat.router.install()`、`chat.commands.install()` 和 `chat.recall.install()` 只显式注册原生路由。
bootstrap 通过 `ChatLifecycle` 安装这些入口，在数据库初始化后准备聊天存储、记忆内核与回写任务，
并注册原生维护任务。保留进程内共享服务，不为去除全局变量而额外构建实例容器。
退出时先停输入和生成任务，再关闭记忆、模型和 HTTP；资源栈同样用于部分启动失败的回收。
模型管理器只在明确调用 `start()` 后开放下一次应用生命周期；关闭失败的实例不能复用。

Bot 监控每 5 分钟用 `get_status` 的 `online/good` 加 `get_cookies` 真探活判定 OneBot 连接：
`get_login_info`、`get_status` 都由协议端本地缓存应答，收包通道卡死时照样成功，
深探活必须是需要会话往返的只读动作，NapCat 的 `get_cookies` 必须带 `domain` 参数。
只有超时、断连这类拿不到响应的情况才判失败；协议端明确回错（retcode、参数校验、
不支持该动作）说明连接是活的，退回快照判定，避免把配置问题误判成掉线去提醒。
首次调用允许冷缓存超时并同轮重试一次，连续 3 次失败才提醒超级用户，同一 Bot 15 分钟内不重复提醒。
提醒不会自动重启容器；能定位到容器时在提醒里给出容器名，由人工检查或重启。
账号到容器按 `onebot11_<账号>.json` 反查，容器用 `ACCOUNT` 显式声明的账号优先，
声明了别的账号的容器不再认领配置目录里的历史文件。

控制台已挂载聊天、长期记忆和独立网页聊天接口。健康状态使用当前应用的 Bot 表与原生调度器；
会话展示名通过 `bot.capabilities.require(Capability.TARGET_LOOKUP).target_name()` 查询，必须同时匹配平台与 Bot，缓存按应用隔离。
V12 用户及成员名称使用[标准字段](https://12.onebot.dev/interface/user/actions/)，不复用 V11 的 nickname 别名。

V11 转发字段按[官方消息段规范](https://github.com/botuniverse/onebot-11/blob/master/message/segment.md)读取，
不接受多种响应结构猜测，也不把消息查询失败转换成另一种 ID 查询。

## OneBot 适配器

OneBot V11/V12 位于 `src/fxbot/platforms/onebot11` 与 `onebot12`，不依赖外部框架或适配器包。
连接地址、令牌和监听配置见[启动配置说明](startup.md)，本节描述协议行为。

### 连接与身份

V11 反向 WebSocket 为 `/onebot/v11/ws`，只接受 Universal 连接；Bot 身份来自 `X-Self-ID`，
必须为有效 ID，事件中的 `self_id` 必须与连接一致。V12 使用
`/onebot/v12/{platform}/{bot_id}/ws` 和 `12.*` 子协议，平台与 Bot 身份同时进入事件和动作帧。
`token` 非空时要求 `Authorization: Bearer <token>`；空串表示不鉴权，但仍校验身份格式、事件归属
和重复连接。同一个 Bot 不允许两个在线连接，关闭开始时先释放在线身份再完成清理。

### 事件与消息

V11 接受消息段数组或显式 CQ 字符串，CQ 只解码一层转义，不把普通文本重新解释为可执行段。
解析后保留原始消息、提及、引用 ID、时间和发送者角色，不主动查询引用内容。入退群、撤回、
群角色变更和群文件上传等通知规范化为核心事件，不进入普通消息路由。未识别的入站段保留为
`onebot11:<type>`，不能直接发送；出站只编码明确支持的段，文本始终以消息数组发送。
V12 使用标准消息段和标准用户/成员名称字段，不复用 V11 的昵称别名。

### 动作与能力

客户端只做动作编码与消息转换，连接鉴权、echo 关联、超时和断线清理由传输层负责。
基础能力包括发送、引用查询、成员/群目录、成员与 Bot 角色、头像、禁言/踢人/管理员/全群禁言/
头衔、撤回、点赞、合并转发和文件发送；文件上传必须显式注入上传策略，不假定远端与 FxBot
共享文件系统。动作超时和失败直接返回，不自动重试写操作。

V11 还提供历史、精华和禁言成员扩展。首次调用扩展动作时通过 `get_version_info` 的 `app_name`
识别实现：NapCat 使用 `reverseOrder=True` 与 `message_seq`，SnowLuma 使用
`reverse_order=True` 与 `message_id`。识别结果只在当前客户端缓存 600 秒，使用单调时钟与实例锁；
未知实现明确拒绝扩展调用，不发送实际动作，也不在失败后猜测另一套参数。
历史响应在解析边界按时间稳定排序，用最早消息作为锚点；分页不前进、身份不符或结构异常
统一作为 `ActionFailed` 交给业务反馈，调用参数错误仍为 `ValueError`。
V12 不提供历史、精华等扩展动作，未定义的平台操作直接拒绝。

### 传输与并发

动作通过 echo 关联响应，每个事件独立启动任务分发；`max_pending` 限制未完成动作请求。
同一优先级响应器仍并发执行。超时和断线会结束等待中的动作，不会重放写操作；
连接关闭先结束动作等待，再关闭传输并注销连接；事件任务留给应用整体关闭时回收。

## QQ 官方适配器

QQ 官方平台使用独立实现，不复用宿主、驱动器或环境变量配置。
连接参数见[启动配置说明](startup.md)，本节只描述协议行为和已接入能力。

### 覆盖范围

| 领域 | 已接入 |
| --- | --- |
| 连接 | Webhook 验签/握手、WebSocket Identify、独立心跳、Resume、固定重连、自动及指定分片 |
| 消息 | 普通群、群 AT、C2C、文本、提及、表情、引用正文及引用索引 |
| 高级消息 | Markdown、模板键盘/自定义键盘、Ark、Embed、预上传媒体；C2C 流式消息、提示键盘、操作按钮 |
| 文件 | URL、内联字节、预上传、无鉴权预签名 PUT、分片完成通知、合并、群/C2C 文件发送 |
| 通知 | 好友增删、收发开关、机器人入退群、群消息开关、成员入退群、入群申请、交互、审核结果 |
| 群管理 | 成员列表/详情、群资料、Bot 状态、禁言设置、申请列表/审批、移除成员、黑名单查询/修改 |
| 撤回 | 按明确目标撤回群/C2C 消息；通用撤回能力可撤回本客户端发送记录中的消息 |

### 平台 API

QQ 独有接口通过显式能力取得，不给最小 BotClient 增加平台方法：

```python
from fxbot.platforms.qq import QQ_API

api = ctx.bot.capabilities.require(QQ_API)
info = await api.get_group_info(group_id=ctx.event.target.target_id)
await api.approval_join_request(
    group_id=ctx.event.target.target_id,
    member_openid="官方成员 OpenID",
    op="approve",
    join_request_id="申请 ID",
)
```

这些接口只做协议调用，不自动套用插件权限；插件须先完成自己的权限和业务校验。
返回值为 JSON 字典，不向外暴露内部 Pydantic 模型；字段与路径保持协议语义。

82 个公开异步入口；群/C2C 接口之外，另有频道、角色、权限、私信、公告、精华、日程、表态、音频和论坛接口：

- 公共：`me`、`url_get`、`shard_url_get`、`put_interaction`。
- C2C：`post_c2c_messages`、`post_c2c_files`、`post_c2c_upload`、
  `post_c2c_upload_prepare`、`post_c2c_upload_part_finish`、`delete_c2c_message`。
- 群消息：`post_group_messages`、`post_group_files`、`post_group_upload`、
  `post_group_upload_prepare`、`post_group_upload_part_finish`、`delete_group_message`。
- 上传：`put_upload_part`。
- 群资料及成员：`post_group_members`、`get_group_info`、`get_group_bot_state`、
  `get_group_members`、`get_group_member`。
- 管理：`get_group_mute_setting`、`set_group_members_mute`、`get_group_join_request_list`、
  `approval_join_request`、`batch_remove_group_members`、`get_group_member_blacklist`、`post_group_member_blacklist`。

### 消息声明

```python
from fxbot.core import Message
from fxbot.platforms.qq.message import markdown, keyboard

await ctx.send(Message([
    markdown({"custom_template_id": "模板 ID", "params": [{"key": "title", "values": ["标题"]}]}),
    keyboard({"id": "键盘模板 ID"}),
]))
```

模块也提供 `ark`、`embed`、`media`、`emoji`、`stream`、`prompt_keyboard`、`action_button`。
官方结构直接使用字典；核心 Message 只保存 `qq:*` 消息段，不认识平台业务。
消息字段选择按协议规则：同类高级段取最后一段，embed、ark、Markdown/键盘优先于媒体。
媒体按图片、视频、音频、文件的顺序选择，远程优先于字节；不自动拆成多条消息。
upload_id 合并只传 upload_id。事件结构错误在解析边界告警跳过，Webhook 仍确认接收。
成员与禁言查询在解析边界验证必需字段，结构异常为 ActionFailed，不把部分成员页伪装成完整结果。
被动消息默认使用当前消息的 msg_id/msg_seq；后台发送可用 qq:passive 段显式传入 passive msg_id，
群/C2C 同时作为 event_id；支持事件被动回复的通知只使用 event_id，不自动添加 msg_seq。
支持交互、机器人入群、成员入群、好友新增事件回复。其他通知不支持直接回复，
会明确报错；显式主动发送仍需账号具备相应权限。
通知处理器可从 `ctx.event.metadata["qq_data"]` 获取原始业务字段。

### 生命周期与错误边界

字段必填项和类型以协议定义为准，不增加 ID 字符集、长度或非空限制。
核心事件必须有带时区的时间：有效时间映射为发生时间，协议仅声明为普通字符串且无法解析的时间使用接收时间。

自动分片共用一个 Bot、HTTP 鉴权、回复序号和事件流。每片持有自己的会话与接收序号；
单片断线不替换账号客户端，全部断线只注销在线身份，重连仍复用同一 Bot。
事件不设固定并发上限；整体关闭回收事件任务并等待子任务清理。
连接与接收异常在单片内按固定间隔重连；事件解析异常不打断连接。
账号关闭仍按独立运行时的所有权契约回收全部任务及资源。

通用 ban 先读取当前禁言成员列表，新增用 add、已禁言用 update、解除用 del；同一客户端串行执行读写，
读失败不执行写操作，也不在写失败后换 op 重试。外部管理员并发修改仍可能使官方拒绝本次写入。
官方 ID 直接参与路径构造，不在本地拒绝 `.`、`..`、空串或其他协议允许的字符串。

大于 10 MiB 的字节媒体自动使用分片上传；不另设 200 MiB 本地限制，实际媒体配额由官方决定。
预签名上传不附带 Bot 鉴权头，不跟随重定向；分片完成接口仅在返回 40093001 时有限重报，
最多三次，固定间隔 5 秒。HTTP 401 会刷新凭证重发一次，其他普通业务失败不自动重发。

这是协议功能覆盖，不代表每个 AppID 都拥有这些官方权限，也不是实网验收。
单元测试使用替身/本机回环，正式使用前仍需在官方测试环境确认权限、模板与媒体格式。

协议依据：[群消息字段](https://bot.q.qq.com/wiki/develop/api-v2/autogen/api/v2_groups_group_openid_messages.post.html)、
[禁言设置](https://bot.q.qq.com/wiki/develop/api-v2/autogen/api/v2_groups_group_openid_restrict_chat_setting.post.html)。
文档未规定的宿主行为按当前实现约定处理；不将测试替身通过视为真机验收。
201/202 视为动作失败，包含 message_audit.audit_id 时抛出 QQAuditPending，可等待审核事件。
其他成功响应保留 JSON 对象、数组等原始形状；非 JSON 响应转为 QQAPIError，空响应返回空对象。

回归包含 237 组 API 请求快照、55 类事件模型、坏事件隔离与本机 WebSocket 闭环。
成员通知时间字段依据[官方成员入群事件](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_member_add.html)；
成员入群事件回复行为按当前协议分支实现。

## 插件注册与后台通知

插件不区分内置和外部。core.plugins 负责统一发现、名称校验和安装，
core.commands 提供响应器创建函数和 Command 权限声明，权限默认值由
Authorizer.declare_commands() 写入，核心不依赖具体业务插件或权限存储实现。
已删除 plugins/catalog.py 和 plugins/_native.py，不保留旧入口或名称别名。

核心固定扫描 src/fxbot/plugins 的直接子包，插件名就是目录名。
无需 plugin.json、plugin_packages 或注册清单，这两项声明和配置机制已删除，不保留兼容解析。
插件直接子包会被导入，必须提供 __plugin_meta__ = PluginMetadata(name="中文名", ...)。
下划线开头或没有 __init__.py 的目录不作为插件；元信息或声明错误直接报告。
启动时还会读取插件目录的 requirements.txt，自动补装缺失项，不升级已安装版本；
安装失败只记录安装器输出（版本冲突单独标记）并继续启动，导入时缺依赖的插件记录后跳过，
其他插件和核心仍可运行。插件依赖的自动安装详见[启动配置说明](startup.md)。

命令声明使用 on_command、on_regex，事件声明使用 on_event、on_message，均返回 Matcher。
通过 @matcher.handle() 顺序添加处理器；支持无参数、单个上下文或明确类型的内建参数绑定，
不按名字猜测业务依赖。响应器参数在注册时编译，配置与匹配函数只读。
核心收集插件及其已导入子模块中的响应器，去重并生成目录名:响应器名权限节点。
name 参数用于稳定权限 ID，display_name 用于中文展示；on_command 的 arguments 是命令后的参数，
on_regex 的 arguments 是完整匹配文本。权限由核心声明，插件不手工安装路由。
控制台 /plugins、/plugins/details、/commands 从当前应用返回插件中文元信息和命令名称。

Rule 使用 & 组合且全部通过，Permission 使用 | 组合且任一通过；均要求严格 True。
自定义权限只能进一步限制，必须与统一权限节点同时通过，不能通过 OR 绕过管理权限。
两种组合按声明顺序短路执行，不并发运行有状态检查。
每个响应器调用只建立一次 HandlerContext；规则、权限和多处理器共享它，state 不跨事件共享。
matcher.send/finish 从当前执行作用域取得上下文，并发和嵌套调用隔离；结束、异常、取消均恢复上下文。
继承了上下文的后台任务在响应器结束后不能继续使用 matcher.send，后台通知应使用捕获的目标。

LoadedPlugin 负责读取和验证定义，PluginRuntime 负责应用内绑定与资源所有权。
先读取全部插件定义并检查全部路由冲突再安装，模块不保存当前应用或连接；
响应器绑定为不可变快照，加载后禁止增添处理器。核心聊天、会员和控制台命令也通过 bind_matchers 装配。
原 CommandDeclaration、函数元数据收集和 @on_command(...) 直接装饰处理器的 API 已删除，无兼容分支。

定时业务使用 @scheduled(interval=60, run_on_start=True)，由核心按插件名隔离任务，
同名任务不重叠、失败由受管任务边界记录，关闭时取消并等待该任务及其清理退出。
任务 context.first_run 只在成功完成一次后变为 False，内部执行状态独立于业务 state 字典，
按应用隔离，失败后仍可重新校准。ScheduledTask 持有排期与执行上下文，不使用循环闭包捕获任务。
直播入口只有普通 store/poller 和定时业务声明，不使用 resource 或后台 Task 管理代码；
首次执行只校准基线，之后才推送。订阅状态路径和文件格式不变。
其余四个插件同样不使用 resource；旧 resource 声明 API 已删除，不保留兼容分支。
验证码每 3 秒检查、扫码每 2 秒检查、一言每 600 秒刷新，周期与业务判断均由各插件自己声明。
日报使用 @scheduled(plan=daily_plan, watch_config=True)；plan 只返回通用排期或 None，
核心负责订阅配置变化和重新排期，不识别日报配置字段。
视频处理保留本次请求的文件 finally 清理，不注册伪周期任务。

普通无状态业务对象可由模块持有；有应用身份或待验证会话的对象通过 context.service(factory)
按插件和应用缓存，避免在模块全局覆盖运行中应用的连接。工厂接收当前应用服务，只在首次使用时调用。
确实有待释放状态的业务对象实现 Service.close；核心先停任务、等待清理，再逆序关闭对象并清空缓存。
插件没有 start/stop 或框架任务生命周期代码，Service.close 只清理自己的待验证/扫码等业务状态。
图片外显使用 @outgoing 同步转换声明，核心负责安装和撤销，不修改平台全局消息类。
不支持旧 Plugin/configure/setup 或 JSON 清单，不提供兼容注册分支。

群管理通过同一个领域服务处理命令和 AI 工具，动作前查询真实成员角色并再次检查授权和连接。
身份未知、权限撤销、连接被替换均不执行写操作；自动处罚只处理已确认的普通成员。
验证码按完整群会话和用户保存待验证状态，关闭、离群、通过或超时后移除；退出清空待验证状态。
V11 扩展调用前自动识别实现，不配置实现白名单；未知实现明确拒绝，禁言列表/全部解禁命令会反馈失败。
V12 未定义的操作直接拒绝。

娱乐功能保留运势卡、资料卡、语录、Doro、点赞、欢迎语、音乐搜索/扫码与 AI 工具。
欢迎语使用结构化消息段及服务生成的图片文件名，不解释文本中的文件路径占位符。
音乐扫码只允许私聊；选择结果隔离群会话及用户，账号共享模式也不跨 Bot。
后台扫码任务由应用拥有，退出取消并等待清理，不改用同账号的新连接发送。
点赞每人每日一次、单次最多十个，不循环调用直到接口报错。
点赞持久化按 Bot QQ 号、用户 QQ 号分层；运势按用户 ID 保存，同一用户当天跨 Bot 共享。
卡池开池当天与次日，全体签文固定为最高档「超好运」，当天已落地的普通签一并升档；
开池日取自卡池接口的 start_time，接口不可用或日期对不上时按普通运势处理。
这两项沿用各自的业务数据结构，不强制套用完整会话键，也不要求改写现有记录。
图片外显使用应用级出站转换，不修改消息类或入站消息；一言缓存每十分钟更新，
不在启动时访问外部服务，首次刷新前使用 Ciallo~。

视频解析仅匹配受支持域名；媒体下载验证公网目标及每次重定向，并限制重定向次数和大小。
不换 HTTP 库、不修改 URL 重试，图片批次有失败则整批失败。取消时回收 FFmpeg。
每次请求只清理自己登记的下载目录，不删除旧缓存或其他请求目录。
`use_base64=true` 直接发送文件内容；false 明确要求 Bot 与 FxBot 共享同一路径，不自动探测。
协议字段按 OneBot V11 协议核对，不引入外部运行时依赖。
订阅操作从 `HandlerContext.event.target` 捕获收件人；持久化数据必须明确平台和 Bot 身份。

`NotificationService` 在后台任务中按完整目标查找连接，复用领域权限与会员策略，
但不构造虚假的用户事件，也不继承订阅操作者的管理员豁免。
通知在异步准入检查后再次验证订阅与连接；离线或已撤销订阅不能改用其他 Bot 发送。
原生权限检查要求插件和命令节点实际存在；缺失节点不表示开放访问。

群日报只通过 `context.app_services.history.messages_between()` 读取核心 `HistoryStore` 的本地
时间窗口归档，转换成 `HistoryMessage` 后统计与分析；已撤回消息不参与分析，不再查询平台历史。
手动命令与自动任务都传入当前应用的 `HistoryStore`。
OneBot V11 客户端提供历史、精华和禁言成员接口，接口注册不等于远端能力确认。
首次调用扩展动作时通过 `get_version_info` 的 `app_name` 确认已支持的实现：
接受明确产品族名称（例如 NapCat.Onebot、SnowLuma）；SnowLuma 使用 `reverse_order=True` 与 `message_id`，
NapCat 使用 `reverseOrder=True` 与 `message_seq`，不通过动作失败切换参数。
未知实现明确拒绝扩展调用，不发送实际扩展动作；识别异常直接传播，不缓存失败、不猜测默认方言。
成功识别在当前客户端缓存十分钟，使用单调时钟与实例锁；同账号重连和不同应用实例均重新识别。
历史页面在解析边界按时间稳定排序，用最早消息作为锚点；同秒消息保留上游相对顺序，不按短 ID 猜先后。
响应结构、身份不符、分页不前进或超预算均作为 ActionFailed，由业务反馈查询失败；调用参数错误仍为 ValueError。
多消息页面锚点不前进时明确失败，不能把部分历史当作完整结果。
查询失败、身份不符或分页预算耗尽不能伪装为空历史。
日报记录、运行锁和图片目录使用完整群会话身份，自动任务在生成与发送两端检查准入。

验证：`python -I -S -X utf8 -m unittest discover -s tests/migration -t .`；
`python -m unittest tests.runtime.test_chat_native`。

## 内置插件行为

内置插件包括群管理/入群验证、娱乐、视频解析、B 站直播、群聊日报、表情包制作、图库、帮助、
无限二代、洛克王国、服务器运维、实用工具、鸣潮表情和 gscore 连接器；插件资源随包提供。
群管理、娱乐、视频解析、B 站直播和群聊日报的行为已在上文说明，其余插件的关键约束：

- 权限白名单、黑名单和 Bot 管理员按用户 ID / 群 ID 判定（QQ 号、群号或 OpenID），
  对所有平台和 Bot 生效。
- 表情包关键词匹配不等待网络；冷缓存只登记需求，由周期任务初始化，完成前提示稍后重试。
- 图库只响应已配置的 API 名称或已安装的本地目录；同名时 API 优先，其余消息继续后续路由。
- 洛克王国资源索引只允许直接子项，解码后校验文件名和落盘边界，不跟随重定向；
  远行商人订阅键与隔离语义保持不变。
- 服务器运维的免确认配置按完整命令精确匹配，管道和重定向等 shell 组合仍需确认；
  确认时先展示命令和目录，由同一用户的后续消息明确确认，否定或提问不算；
  执行任务属于触发它的应用，应用关闭会取消并等待命令清理。
- 帮助、无限二代、实用工具和鸣潮表情分别按帮助图配置、聊天 hook、评分服务和角色缓存工作，
  不访问真实平台或外部服务也能在测试中加载。
- gscore 连接器在控制台配置 gsuid_core 地址、Token 与连接 Bot ID，转发 OneBot11/12 和 QQ 官方事件；
  平台适配器按注册表扩展，新增平台只需实现 `adapters/base.py` 的接口并注册。

## 服务、能力与错误边界

`ServiceScope` 按工厂对象身份缓存实例，并保留工厂引用；同名 lambda、闭包、partial
和不可哈希的可调用对象不会串用缓存。作用域属于当前应用，关闭后拒绝创建服务；
按创建逆序关闭 `Service`，同一实例只关闭一次，单项失败不阻止其他资源清理。

`BotClient` 只要求身份、能力注册表、出站转换与 `send()`。
可选操作使用独立 Protocol；平台仅注册真实实现，不提供未支持操作的空壳方法。
`Capabilities.provide()` 返回新的不可变注册表，`require()` 的返回类型由能力键确定，
允许能力由客户端以外的对象提供。缺失能力在这一边界明确抛出 `UnsupportedCapability`。

配置读取只对 I/O 错误、格式错误和声明的校验失败执行既定历史回退。
校验器以 `ValueError` 表示输入不合法；`RuntimeError`、`TypeError` 等内部错误直接暴露，
不能伪装成损坏配置并静默使用默认值。

核心上下文通过 `Configuration`、`Authorization`、`Notifications` 和 `ApplicationServices`
窄协议引用服务，不把权限实现或业务类型导入标准库核心。
当前事件使用 EventContext / current_event_context；HandlerContext.app_services 和 TaskContext.app_services
显式指向应用服务。配置订阅直接使用 configuration，不再绕经权限服务。
通用 BotOffline / ActionFailed 位于 core.errors，平台层不依赖 runtime.actions 的异常定义。
`uvx --from "mypy>=1.10,<2" mypy` 检查核心接口；这是限定范围的类型检查，
不表示整个业务仓库已严格类型化，协议 JSON 数据边界仍保留 `Any`。

## 消息历史

`fxbot.core.history.HistoryStore` 是核心消息历史服务，独立于控制台：

- 自行注册事件前置钩子和发送记录器，把入站、出站消息写入 `data/db/history.db`；
- 所有平台共用一张表，按 `(platform, bot_id, kind, target_id)` 分区；
- 文本及身份、引用关系长期保存；媒体直接在归档中保留原始链接，不再维护独立富媒体缓存；
- 远程媒体由浏览器按原链接加载，链接失效时按类型占位展示；不为历史下载原文件或生成缩略图；详见 [Bot 操作台](bot-ops.md)；
- 插件和后台任务通过 `context.app_services.history` 只读调用
  `page`、`messages_between`、`changes`、`activities`、`find_reply`；
- 写入方法不对外暴露，由核心服务自己调用。
