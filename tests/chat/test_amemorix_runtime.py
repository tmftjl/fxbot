"""A_Memorix 内核随 AI 对话总开关与作息挂起。"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fxbot.chat.amemorix import runtime as runtime_module


class _FakeKernel:
    """只记录初始化与关闭，验证生命周期判定。"""

    def __init__(self, **_kwargs) -> None:
        self.running = False

    async def initialize(self) -> None:
        self.running = True

    async def shutdown(self) -> None:
        self.running = False


def _config(enabled: bool) -> SimpleNamespace:
    return SimpleNamespace(get_system=lambda: {"chat": {"enabled": enabled}})


def _plugin(enabled: bool = True) -> SimpleNamespace:
    return SimpleNamespace(
        plugin=SimpleNamespace(enabled=enabled),
        model_dump=lambda: {},
    )


class AMemorixRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def make(self, *, chat_enabled: bool, allowed: bool = True):
        """构造一个依赖全部打桩的运行时。"""
        runtime = runtime_module.AMemorixRuntime()
        patchers = (
            patch.object(runtime_module, "load_amemorix_config", lambda: _plugin()),
            patch.object(runtime_module, "background_model_allowed", lambda *a, **k: allowed),
            patch.object(runtime_module, "get_config_manager", lambda: _config(chat_enabled)),
            patch.object(runtime_module, "SDKMemoryKernel", _FakeKernel),
        )
        for patcher in patchers:
            patcher.start()
            self.addCleanup(patcher.stop)
        return runtime

    async def test_ai_disabled_keeps_kernel_suspended(self) -> None:
        runtime = self.make(chat_enabled=False)
        self.assertFalse(await runtime.start())
        self.assertIsNone(runtime._kernel)
        self.assertTrue(runtime.suspended)

    async def test_ai_enabled_starts_kernel(self) -> None:
        runtime = self.make(chat_enabled=True)
        self.assertTrue(await runtime.start())
        self.assertTrue(runtime.available)

    async def test_schedule_suspends_when_ai_disabled(self) -> None:
        runtime = self.make(chat_enabled=True)
        await runtime.start()
        with patch.object(runtime_module, "get_config_manager", lambda: _config(False)):
            await runtime.sync_schedule()
        self.assertTrue(runtime.suspended)
        self.assertIsNone(runtime._kernel)

    async def test_schedule_resumes_after_ai_reenabled(self) -> None:
        runtime = self.make(chat_enabled=False)
        await runtime.sync_schedule()
        self.assertTrue(runtime.suspended)
        with (
            patch.object(runtime_module, "get_config_manager", lambda: _config(True)),
            patch.object(runtime_module, "background_model_allowed", lambda *a, **k: True),
        ):
            await runtime.sync_schedule()
        self.assertFalse(runtime.suspended)
        self.assertTrue(runtime.available)
