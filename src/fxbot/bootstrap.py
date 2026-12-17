"""独立应用装配入口。"""

from __future__ import annotations

from contextlib import AsyncExitStack, suppress
from dataclasses import dataclass

from loguru import logger

from fxbot.core.types import Event
from fxbot.utils.paths import data_dir, config_dir, plugins_dir
from fxbot.core.plugins import PluginContext, load_plugins, discover_plugins
from fxbot.core.application import Application

from .db import init_database, close_database
from .config import SYSTEM_DEFAULTS, ConfigManager, get_manager
from .console import account, log_store, log_stream
from .core.history import HistoryStore
from .chat.lifecycle import ChatLifecycle
from .core.scheduler import Job, Interval, Scheduler
from .runtime.malloc import enabled as malloc_tuning_enabled, configure as configure_malloc, trim_async
from .membership.gate import MembershipGate
from .runtime.bot_ops import BotOpsStore
from .runtime.browser import install as install_browser_renderer
from .membership.guard import membership_guard
from .membership.tasks import MembershipMaintenance
from .runtime.commands import install
from .runtime.settings import Settings, BotSwitchGate, SettingsState
from .membership.service import membership_service
from .permission.helpers import upsert_plugin_defaults, upsert_command_defaults
from .permission.storage import get_storage
from .membership.commands import MembershipCommands
from .console.chat_channel import console_chat
from .platforms.qq.service import QQService
from .runtime.db_migration import drop_legacy_model_usage, migrate_legacy_databases
from .runtime.message_stats import MessageStats
from .runtime.notifications import NotificationService
from .runtime.stats_collect import record_send as record_stats_send
from .runtime.stats_service import install as install_stats
from .runtime.system_commands import install as install_system_commands
from .permission.authorization import Authorizer
from .permission.message_policy import MessagePolicy
from .runtime.plugin_dependencies import ensure_plugin_dependencies


@dataclass(frozen=True, slots=True)
class Runtime:
    """装配根显式保存应用及业务服务，不通过宿主查找。"""

    application: Application
    configuration: ConfigManager
    membership: MembershipMaintenance
    scheduler: Scheduler
    authorizer: Authorizer
    chat: ChatLifecycle
    qq: QQService
    message_stats: MessageStats
    bot_ops: BotOpsStore
    history: HistoryStore
    settings_state: SettingsState


_dependencies_checked = False


def create_runtime(settings: Settings) -> Runtime:
    """基础命令和目录发现的插件使用同一注册流程。"""
    global _dependencies_checked
    configure_malloc()
    plugins = discover_plugins()
    # 核心为每个插件创建独立配置目录：目录名即插件名，内含该插件的配置与权限文件。
    for definition in plugins:
        config_dir(definition.name)
    if not _dependencies_checked:
        # 同一进程只检查一次；只补缺失，不升级已装版本。冲突记录后继续装配。
        ensure_plugin_dependencies((definition.name for definition in plugins), plugins_dir())
        _dependencies_checked = True
    settings_state = SettingsState(settings)
    migrate_legacy_databases()
    drop_legacy_model_usage()
    bot_ops = BotOpsStore()
    history = HistoryStore()
    application = Application(history=history)
    message_stats = MessageStats()
    application.add_send_observer(message_stats.record_send)
    application.add_send_recorder(history.record_send)
    config = get_manager()
    scheduler = Scheduler(application)
    authorizer = Authorizer(config, get_storage())
    notifications = NotificationService(application, config, authorizer, membership_guard)
    maintenance = MembershipMaintenance(application, config, membership_service, membership_guard, scheduler)
    chat = ChatLifecycle(application, config, scheduler)
    resources = AsyncExitStack()

    async def start_services() -> None:
        """配置初始化先于数据库连接和业务调度。"""
        config.bootstrap()
        # 旧版 chat.providers 扁平结构迁移为 vendors + models 两级配置。
        from .chat.providers.layout import migrate_chat_layout

        system = config.get_system()
        if isinstance(system.get("chat"), dict) and migrate_chat_layout(system["chat"]):
            config.register("system", SYSTEM_DEFAULTS).save(system)
        upsert_plugin_defaults("runtime", level="member", scene="all")
        upsert_command_defaults("runtime", "ping", level="member", scene="all")
        upsert_plugin_defaults("chat", level="member", scene="all")
        get_storage().flush()
        log_store.start()
        resources.callback(log_store.shutdown)
        log_stream.start()
        resources.callback(log_stream.stop)
        account.ensure_account()
        resources.push_async_callback(close_database)
        await init_database()
        # 旧版操作台历史库不再读取；按迁移约定直接丢弃。
        for suffix in ("", "-wal", "-shm"):
            with suppress(OSError):
                (data_dir("db") / f"bot_ops_history.db{suffix}").unlink(missing_ok=True)
        maintenance.configure()
        resources.callback(config.subscribe(maintenance.configure))
        application.spawn(scheduler.run(), name="scheduler")
        if malloc_tuning_enabled():
            scheduler.set(Job("malloc-trim", Interval(600), trim_async))

    application.resource(start_services, resources.aclose)
    application.resource(lambda: history.start(application), history.stop)
    application.resource(lambda: bot_ops.start(application), bot_ops.stop)
    application.resource(lambda: message_stats.start(application), message_stats.stop)
    stats_service = install_stats(application)

    async def import_legacy_stats() -> None:
        """首次启动导入旧统计；失败只记录，不阻断控制台或聊天启动。"""
        try:
            result = await stats_service.import_legacy_once()
            logger.info("[Stats] 旧统计导入结果: {}", result)
        except Exception:
            logger.opt(exception=True).warning("[Stats] 旧统计导入失败，新统计继续运行")

    async def close_legacy_stats() -> None:
        """导入没有独立资源需要释放，保留成对的生命周期声明。"""
        return None

    application.resource(import_legacy_stats, close_legacy_stats)

    async def record_stats_send_recorder(bot, target, message, result) -> None:
        """成功发送统一入统计队列；统计故障不影响实际发送。"""
        try:
            record_stats_send(bot, target, message, result=result)
        except Exception:
            logger.opt(exception=True).debug("[Stats] 记录发送统计失败，已忽略")

    application.add_send_recorder(record_stats_send_recorder)
    application.paused = False

    async def pause_gate(_event: Event) -> bool:
        """控制台暂停时丢弃全部事件分发，Web 控制台仍保持可用。"""
        return not bool(getattr(application, "paused", False))

    # 暂停优先于记录和业务准入，避免暂停期间继续产生消息记录或回复。
    application.router.add_preprocessor(pause_gate)
    # 停用账号的事件在记录和业务准入之前丢弃，避免产生任何处理副作用。
    application.router.add_preprocessor(BotSwitchGate(settings_state))
    application.router.add_preprocessor(history.capture)
    application.router.add_preprocessor(bot_ops.observe)
    application.router.add_preprocessor(MembershipGate(config, membership_guard))
    application.router.add_preprocessor(MessagePolicy(config))
    MembershipCommands(application, config, membership_service, membership_guard, settings, maintenance).install()
    install_browser_renderer(application)
    install_system_commands(application, config)
    install(application, authorizer)
    load_plugins(PluginContext(application, scheduler, authorizer, notifications, config, history), plugins)
    chat.install(authorizer)

    async def start_console() -> None:
        console_chat.start(application)

    application.resource(start_console, console_chat.stop)
    qq = QQService(application, settings, history)
    application.resource(qq.start, qq.close)
    return Runtime(
        application,
        config,
        maintenance,
        scheduler,
        authorizer,
        chat,
        qq,
        message_stats,
        bot_ops,
        history,
        settings_state,
    )
