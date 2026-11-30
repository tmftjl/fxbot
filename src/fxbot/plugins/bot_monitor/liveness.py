"""宿主机容器发现与重启，供 Bot 监控定位账号对应的 NapCat 容器。"""

from __future__ import annotations

import asyncio
from typing import Any

from loguru import logger

DISCOVERY_TTL = 600.0
"""账号与容器对应关系的缓存时长。"""

CONFIG_DIR = "/app/napcat/config"
"""容器内 OneBot 配置目录，用于从 onebot11_<账号>.json 反查容器。"""


async def _run(*args: str) -> tuple[int, str]:
    """执行宿主机命令并返回退出码与标准输出，调用方自行判定失败。"""
    try:
        process = await asyncio.create_subprocess_exec(
            *args,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except (OSError, NotImplementedError):
        return 127, ""
    output, _ = await process.communicate()
    return process.returncode or 0, output.decode("utf-8", "ignore")


async def _declared_account(name: str) -> str:
    """容器通过 ACCOUNT 环境变量显式声明的账号，用于优先于配置目录里的历史文件。"""
    code, output = await _run("docker", "inspect", name, "--format", "{{range .Config.Env}}{{println .}}{{end}}")
    if code != 0:
        return ""
    for line in output.splitlines():
        if line.startswith("ACCOUNT="):
            return line.split("=", 1)[1].strip().strip('"')
    return ""


async def discover_containers(state: dict[str, Any], moment: float) -> dict[str, str]:
    """扫描运行中的容器，按 onebot11_<账号>.json 建立账号到容器的映射。

    配置目录会残留已迁走的旧账号文件，所以容器用 ACCOUNT 显式声明的账号优先；
    显式声明了别的账号的容器，不再认领旧文件对应的账号，避免重启错容器。
    """
    cached = state.get("containers")
    if isinstance(cached, dict) and moment - float(state.get("discovered_at") or 0.0) < DISCOVERY_TTL:
        return cached

    declared: dict[str, str] = {}
    claims: dict[str, list[str]] = {}
    code, output = await _run("docker", "ps", "--format", "{{.Names}}")
    if code == 0:
        for name in output.split():
            account = await _declared_account(name)
            if account:
                declared[name] = account
                claims.setdefault(account, []).insert(0, name)
            code, files = await _run("docker", "exec", name, "sh", "-c", f"ls {CONFIG_DIR} 2>/dev/null")
            if code != 0:
                continue
            for entry in files.split():
                if entry.startswith("onebot11_") and entry.endswith(".json"):
                    claims.setdefault(entry[len("onebot11_") : -len(".json")], []).append(name)

    mapping: dict[str, str] = {}
    for account, candidates in claims.items():
        usable = [name for name in candidates if declared.get(name, account) == account]
        if not usable:
            continue
        explicit = [name for name in usable if name in declared]
        mapping[account] = (explicit or usable)[0]
    state["containers"] = mapping
    state["discovered_at"] = moment
    return mapping


async def restart_container(name: str) -> bool:
    """重启指定容器，返回是否成功。"""
    code, _ = await _run("docker", "restart", name)
    if code != 0:
        logger.warning("[BotMonitor] 重启容器 {} 失败（退出码 {}）", name, code)
        return False
    return True
