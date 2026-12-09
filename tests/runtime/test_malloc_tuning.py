"""进程级 glibc malloc 调参与周期 trim 的单元测试。"""

from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fxbot.runtime import malloc


class MallocTuningTests(unittest.TestCase):
    def test_configure_sets_arena_max_and_trim_threshold(self) -> None:
        libc = Mock()
        with patch.object(malloc, "_LIBC", libc):
            malloc.configure()
        self.assertEqual(
            [call.args for call in libc.mallopt.call_args_list],
            [(-8, 2), (-1, 131072)],
        )

    def test_configure_failure_is_ignored(self) -> None:
        libc = Mock()
        libc.mallopt.side_effect = OSError("no mallopt")
        with patch.object(malloc, "_LIBC", libc):
            malloc.configure()

    def test_trim_calls_malloc_trim_and_returns_result(self) -> None:
        libc = Mock()
        libc.malloc_trim.return_value = 1
        with patch.object(malloc, "_LIBC", libc):
            self.assertEqual(malloc.trim(), 1)
        libc.malloc_trim.assert_called_once_with(0)

    def test_disabled_libc_is_noop(self) -> None:
        with patch.object(malloc, "_LIBC", None):
            self.assertFalse(malloc.enabled())
            malloc.configure()
            self.assertEqual(malloc.trim(), 0)

    def test_env_can_disable_loading(self) -> None:
        with patch.object(sys, "platform", "linux"), patch.dict(os.environ, {"FXBOT_MALLOC_TUNING": "0"}):
            self.assertIsNone(malloc._load_libc())

    def test_non_linux_does_not_load_libc(self) -> None:
        with patch.object(sys, "platform", "win32"):
            self.assertIsNone(malloc._load_libc())

    def test_libc_without_symbols_is_rejected(self) -> None:
        with (
            patch.object(sys, "platform", "linux"),
            patch.object(malloc.ctypes, "CDLL", return_value=SimpleNamespace()),
        ):
            self.assertIsNone(malloc._load_libc())

    def test_libc_with_symbols_is_accepted(self) -> None:
        libc = Mock()
        with patch.object(sys, "platform", "linux"), patch.object(malloc.ctypes, "CDLL", return_value=libc):
            self.assertIs(malloc._load_libc(), libc)


class MallocTrimAsyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_trim_async_runs_trim(self) -> None:
        with patch.object(malloc, "trim", return_value=1) as trim:
            await malloc.trim_async()
        trim.assert_called_once_with()
