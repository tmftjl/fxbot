"""有界 shell 任务、按超级用户表态的一次性确认、进程清理及逐条执行审计。"""

from __future__ import annotations

import os
import re
import sys
import json
import time
import signal
import asyncio
from uuid import uuid4
from pathlib import Path
from dataclasses import field, dataclass
from collections.abc import Callable, Iterable

from loguru import logger

from ...utils.tz import now
from ...utils.paths import data_dir
from ...core.application import Application, ApplicationState

COMMAND_TIMEOUT = 60.0
FOREGROUND_DEFAULT_TIMEOUT_MS = 120_000
FOREGROUND_MAX_TIMEOUT_MS = 600_000
BACKGROUND_DEFAULT_TIMEOUT_MS = 1_800_000
BACKGROUND_MAX_TIMEOUT_MS = 7_200_000
CONFIRM_TTL = 120.0
OUTPUT_LIMIT = 4000
MAX_COMMAND_CHARS = 12000
MAX_ACTIVE_COMMANDS = 8
_METACHARS = re.compile(r"[\n\r;&|><`$()%{}]")
_CONFIRM_REPLIES = frozenset({"确认", "确认执行", "同意执行", "执行", "跑吧", "行", "yes", "confirm"})
_PERMANENT_REPLIES = frozenset(
    {
        "确认执行永久",
        "确认执行 永久",
        "永久确认执行",
        "永久允许",
        "永久同意",
        "以后都允许",
        "以后都同意",
        "一直允许",
        "always",
        "always allow",
    }
)


def resolve_timeout_ms(value: int | None, *, background: bool) -> int:
    """按 Claude Code 的 Bash 规则归一化超时：非法值取默认，超过上限截断。"""
    default = BACKGROUND_DEFAULT_TIMEOUT_MS if background else FOREGROUND_DEFAULT_TIMEOUT_MS
    maximum = BACKGROUND_MAX_TIMEOUT_MS if background else FOREGROUND_MAX_TIMEOUT_MS
    if value is None or isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    if number <= 0:
        return default
    return min(number, maximum)


def is_permanent_reply(reply: str) -> bool:
    """回执是否明确选择了「永久允许」；其余肯定说法只算本次。"""
    text = reply.strip().rstrip("。.!！").casefold()
    return text in _PERMANENT_REPLIES


def needs_confirmation(command: str, allow: Iterable[str] | None = None) -> bool:
    """只有显式给出的完整命令免确认；参数、大小写和 shell 组合均不猜测等价性。"""
    value = command.strip()
    if _METACHARS.search(value):
        return True
    rules = () if allow is None else allow
    return value not in {item.strip() for item in rules}


def audit(action: str, session_id: str, **details) -> None:
    """执行前审计失败即不启动，日志限量轮转且不保存命令输出。"""
    path = data_dir("server_admin") / "audit.jsonl"
    if path.exists() and path.stat().st_size > 5 * 1024 * 1024:
        for index in range(2, 0, -1):
            old = path.with_suffix(f".jsonl.{index}")
            if old.exists():
                old.replace(path.with_suffix(f".jsonl.{index + 1}"))
        path.replace(path.with_suffix(".jsonl.1"))
    record = {"time": now().isoformat(), "action": action, "session_id": session_id, **details}
    descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        stream.flush()


@dataclass
class Command:
    """一条不可变执行意图的运行状态，确认编号同执行任务编号。"""

    session_id: str
    command: str
    cwd: str
    authorize: Callable[[], bool] = field(repr=False)
    application: Application = field(repr=False)
    id: str = field(default_factory=lambda: uuid4().hex[:12])
    created: float = field(default_factory=time.monotonic)
    status: str = "pending"
    shown: bool = False
    source: str = field(default="", repr=False)
    output: str = ""
    truncated: bool = False
    returncode: int | None = None
    task: asyncio.Task | None = field(default=None, repr=False)
    background: bool = False
    foreground_timeout_ms: int = FOREGROUND_DEFAULT_TIMEOUT_MS
    limit_seconds: float | None = None
    timed_out_after_ms: int | None = None
    notify: bool = False
    on_finish: Callable[["Command"], None] | None = field(default=None, repr=False)

    def result(self) -> dict:
        """返回有界输出，不把执行上下文或权限闭包交给模型。"""
        data = {
            "job_id": self.id,
            "status": self.status,
            "command": self.command,
            "cwd": self.cwd,
            "output": self.output,
            "truncated": self.truncated,
            "returncode": self.returncode,
        }
        if self.background or self.timed_out_after_ms is not None:
            data["background"] = True
            data["background_task_id"] = self.id
        if self.timed_out_after_ms is not None:
            data["timed_out_after_ms"] = self.timed_out_after_ms
        return data


class CommandExecutor:
    """按会话管理 shell 任务：默认前台阻塞等待，支持超时转后台和显式后台任务。"""

    def __init__(self) -> None:
        self.jobs: dict[str, Command] = {}
        self.stopping = False

    def _prune(self) -> None:
        """主动清理过期待确认记录及历史输出，不无限保留敏感命令。"""
        for job in list(self.jobs.values()):
            if job.status == "pending" and job.application.state is not ApplicationState.RUNNING:
                job.status = "cancelled"
            if job.status == "pending" and time.monotonic() - job.created >= CONFIRM_TTL:
                job.status = "expired"
                audit("expired", job.session_id, job_id=job.id)
        finished = [job for job in self.jobs.values() if job.status not in {"pending", "running"}]
        for job in finished[:-100]:
            self.jobs.pop(job.id, None)

    def submit(
        self,
        session_id: str,
        command: str,
        cwd: str,
        authorize: Callable[[], bool],
        allow: Iterable[str] | None = None,
        auto_run_all: bool = False,
        *,
        application: Application,
        auto_run: bool | None = None,
        timeout_ms: int | None = None,
        background: bool = False,
        on_finish: Callable[[Command], None] | None = None,
    ) -> dict:
        """保存确切命令后返回确认请求或启动任务，启动前再次校验权限。

        ``auto_run`` 由上层权限决策给出；为 None 时沿用旧的免确认清单判定。
        """
        self._prune()
        if self.stopping or application.state is not ApplicationState.RUNNING or not authorize():
            raise PermissionError("执行权限不足")
        if not command.strip() or len(command) > MAX_COMMAND_CHARS or "\x00" in command:
            raise ValueError("命令不能为空、包含空字节或超过 12000 字")
        if cwd and not Path(cwd).is_absolute():
            raise ValueError("工作目录必须为绝对路径")
        directory = Path(cwd or os.getcwd()).resolve(strict=True)
        if not directory.is_dir():
            raise ValueError("工作目录无效")
        active = [job for job in self.jobs.values() if job.status in {"pending", "running"}]
        if any(job.session_id == session_id and job.status == "pending" for job in active):
            raise ValueError("已有待确认的命令，请先确认或取消")
        if len(active) >= MAX_ACTIVE_COMMANDS:
            raise ValueError("运行中的任务过多，请先等待或停止部分任务")
        foreground_timeout = resolve_timeout_ms(timeout_ms, background=False)
        background_timeout = resolve_timeout_ms(timeout_ms, background=True)
        job = Command(
            session_id,
            command,
            str(directory),
            authorize,
            application,
            background=background,
            foreground_timeout_ms=0 if background else foreground_timeout,
            limit_seconds=(background_timeout if background else BACKGROUND_DEFAULT_TIMEOUT_MS) / 1000,
            notify=background,
            on_finish=on_finish,
        )
        audit(
            "submitted",
            session_id,
            job_id=job.id,
            command=command,
            cwd=str(directory),
            background=background,
            timeout_ms=background_timeout if background else foreground_timeout,
        )
        self.jobs[job.id] = job
        if auto_run is None:
            auto_run = auto_run_all or not needs_confirmation(command, allow)
        if auto_run:
            self._start(job)
        return job.result()

    def _start(self, job: Command) -> None:
        """同步消费待确认状态，确保并发确认最多执行一次。"""
        if (
            job.status != "pending"
            or not job.authorize()
            or self.stopping
            or job.application.state is not ApplicationState.RUNNING
        ):
            raise PermissionError("确认已失效")
        audit("execution_start", job.session_id, job_id=job.id, command=job.command, cwd=job.cwd)
        job.status = "running"
        job.task = job.application.spawn(self._run(job), name=f"server-admin-{job.id}")

    def confirm(self, session_id: str, source: str, reply: str = "") -> dict:
        """只能由超级用户随后一轮明确表态执行；同一事件里的自我确认无效。"""
        job = self._pending(session_id)
        if job is None or not source or job.source == source:
            raise ValueError("没有匹配的待确认命令，或确认已过期")
        if reply.strip().rstrip("。.!！").casefold() not in _CONFIRM_REPLIES and not is_permanent_reply(reply):
            raise PermissionError("请明确回复「确认执行」或「确认执行 永久」后再执行；否定、问题和其他内容不构成确认")
        audit("confirmed", session_id, job_id=job.id, reply=reply[:500])
        self._start(job)
        return job.result()

    def _pending(self, session_id: str) -> Command | None:
        """本会话唯一已展示且未过期的待确认任务。"""
        self._prune()
        jobs = [
            job for job in self.jobs.values() if job.session_id == session_id and job.status == "pending" and job.shown
        ]
        return jobs[0] if len(jobs) == 1 else None

    def pending(self, session_id: str) -> dict | None:
        """返回待确认任务的公开字段，供提示词告诉模型当前在等哪条命令。"""
        job = self._pending(session_id)
        return job.result() if job else None

    def presented(self, session_id: str, identifier: str, source: str = "") -> None:
        """只有确认消息成功发送后才开放确认，并记下提交它的事件。"""
        job = self.jobs.get(identifier)
        if job is not None and job.session_id == session_id and job.status == "pending":
            job.shown = True
            job.source = source
            audit("confirmation_presented", session_id, job_id=identifier)

    def query(self, session_id: str, identifier: str) -> dict:
        """只允许查看自己会话的任务。"""
        self._prune()
        job = self.jobs.get(identifier)
        if job is None or job.session_id != session_id:
            raise ValueError("任务不存在或不属于当前会话")
        if not job.authorize():
            self.cancel(session_id)
            raise PermissionError("执行权限不足")
        return job.result()

    def mark_backgrounded(self, identifier: str, timeout_ms: int) -> bool:
        """把超时的前台任务标记为自动转入后台，完成后会走通知回调。"""
        job = self.jobs.get(identifier)
        if job is None or job.status not in {"pending", "running"}:
            return False
        job.timed_out_after_ms = timeout_ms
        job.notify = True
        try:
            audit("backgrounded", job.session_id, job_id=job.id, timed_out_after_ms=timeout_ms)
        except Exception:
            logger.opt(exception=True).error("[ServerAdmin] 后台化审计失败")
        return True

    def cancel(self, session_id: str) -> bool:
        """撤销所有该会话待确认任务，并取消在途 shell。"""
        changed = False
        for job in self.jobs.values():
            if job.session_id != session_id or job.status not in {"pending", "running"}:
                continue
            job.notify = False
            if job.task is not None:
                job.application.cancel(job.task)
            job.status = "cancelled"
            changed = True
            try:
                audit("cancelled", session_id, job_id=job.id)
            except Exception:
                logger.opt(exception=True).error("[ServerAdmin] 取消审计失败，仍停止进程")
        return changed

    def cancel_job(self, session_id: str, identifier: str) -> bool:
        """停止本会话指定的运行中或待确认任务（对应 Claude Code TaskStop）。"""
        self._prune()
        job = self.jobs.get(identifier)
        if job is None or job.session_id != session_id or job.status not in {"pending", "running"}:
            return False
        job.notify = False
        if job.task is not None:
            job.application.cancel(job.task)
        job.status = "cancelled"
        try:
            audit("cancelled", session_id, job_id=job.id)
        except Exception:
            logger.opt(exception=True).error("[ServerAdmin] 取消审计失败，仍停止进程")
        return True

    async def stop(self) -> None:
        """停机撤销确认并等所有子进程清理完毕。"""
        self.stopping = True
        for session_id in {job.session_id for job in self.jobs.values()}:
            self.cancel(session_id)
        await asyncio.gather(*(job.task for job in self.jobs.values() if job.task is not None), return_exceptions=True)

    async def _run(self, job: Command) -> None:
        """流式排空输出并限量保留，超时、撤权和取消都清理整个进程组。"""
        process = None
        windows_job = None
        readers: list[asyncio.Task] = []
        try:
            if not job.authorize():
                job.status = "cancelled"
                return
            if os.name == "nt":
                from .windows_job import WindowsJob

                windows_job = WindowsJob()
                # 子进程先等待 stdin 握手，纳入 Job 后才允许执行 shell，避免派生进程竞态。
                script = (
                    "import sys,subprocess; sys.stdin.buffer.read(1); sys.exit(subprocess.call(sys.argv[1],shell=True))"
                )
                process = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-c",
                    script,
                    job.command,
                    cwd=job.cwd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    creationflags=0x08000000,
                )
                windows_job.assign(process.pid)
                input_pipe = process.stdin
                assert input_pipe is not None  # stdin=PIPE 的确定契约
                input_pipe.write(b"1")
                await input_pipe.drain()
                input_pipe.close()
            else:
                process = await asyncio.create_subprocess_shell(
                    job.command,
                    cwd=job.cwd,
                    stdin=asyncio.subprocess.DEVNULL,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.STDOUT,
                    start_new_session=True,
                )

            output_pipe = process.stdout
            assert output_pipe is not None  # stdout=PIPE 的确定契约

            async def read_output() -> None:
                """按字节限量保留但始终排空管道，避免子进程阻塞和无限内存。"""
                collected = bytearray()
                while chunk := await output_pipe.read(4096):
                    available = max(0, OUTPUT_LIMIT * 4 - len(collected))
                    collected.extend(chunk[:available])
                    if len(chunk) > available:
                        job.truncated = True
                    text = collected.decode("utf-8", errors="replace")
                    job.truncated = job.truncated or len(text) > OUTPUT_LIMIT
                    job.output = text[:OUTPUT_LIMIT]

            async def watch_permission() -> None:
                """运行期间持续重查开关与超级用户身份。"""
                while True:
                    if not job.authorize() or self.stopping:
                        raise PermissionError("运行权限已撤销")
                    await asyncio.sleep(0.5)

            reader = asyncio.create_task(read_output())
            waiter = asyncio.create_task(process.wait())
            watcher = asyncio.create_task(watch_permission())
            readers = [reader, waiter, watcher]

            async def collect_result() -> None:
                """shell 与管道都结束才算完成，后台子进程占用管道期间也持续检查撤权。"""
                job.returncode = await waiter
                await reader

            collector = asyncio.create_task(collect_result())
            readers.append(collector)

            async def wait_command() -> None:
                """等待命令与输出完成，同时允许撤权提前打断。"""
                completed, _ = await asyncio.wait({collector, watcher}, return_when=asyncio.FIRST_COMPLETED)
                for task in completed:
                    task.result()
                await collector

            limit = job.limit_seconds if job.limit_seconds is not None else COMMAND_TIMEOUT
            await asyncio.wait_for(wait_command(), limit)
            job.status = "completed"
        except TimeoutError:
            job.status = "timeout"
        except asyncio.CancelledError:
            job.status = "cancelled"
            raise
        except PermissionError:
            job.status = "cancelled"
        except Exception:
            job.status = "failed"
            logger.opt(exception=True).warning("[ServerAdmin] 命令任务失败")
        finally:
            if windows_job is not None:
                windows_job.close()
                if process is not None and process.returncode is None:
                    try:
                        process.kill()
                    except ProcessLookupError:
                        pass
            elif process is not None and sys.platform != "win32":
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            for task in readers:
                task.cancel()
            if process is not None:
                await process.wait()
            await asyncio.gather(*readers, return_exceptions=True)
            try:
                audit("execution_end", job.session_id, job_id=job.id, status=job.status, returncode=job.returncode)
            except Exception:
                logger.opt(exception=True).error("[ServerAdmin] 执行终态审计失败")
            if job.on_finish is not None:
                try:
                    job.on_finish(job)
                except Exception:
                    logger.opt(exception=True).debug("[ServerAdmin] 任务完成回调失败")


executor = CommandExecutor()
