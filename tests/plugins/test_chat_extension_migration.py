"""无限二代迁移后的模型 hook 与原有守卫，不调用真实 shell 或模型。"""

from __future__ import annotations

import unittest
from copy import deepcopy
from types import SimpleNamespace
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

from fxbot.chat import hooks
from fxbot.config import SYSTEM_DEFAULTS, get_manager
from fxbot.chat.providers import LLMResponse, provider_manager
from fxbot.chat.session_hooks import _policies
from fxbot.plugins.infinite_gen2 import integration as infinite

BASE = "onebot11:100:private:200"


class PluginChatMigrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(infinite, "is_enabled", return_value=False))

    def request(self):
        from fxbot.chat.providers import LLMRequest

        return LLMRequest(
            messages=[{"role": "system", "content": "selected persona"}, {"role": "user", "content": "hello"}],
            provider_id="chosen",
            model="chosen-model",
            temperature=0.3,
            phase="reply",
        )

    async def test_infinite_prompt_is_idempotent_and_removed_when_disabled(self):
        from fxbot.chat.types import ChatRequest
        from fxbot.chat.context import ChatContext
        from fxbot.chat.service import ChatService
        from fxbot.chat.session import ChatSessionStore

        context = ChatContext(
            ChatService(ChatSessionStore()),
            ChatRequest(BASE, "200", None, "hello", "turn", "message", "private"),
        )
        request = self.request()
        original = deepcopy(request.messages)
        with patch.object(infinite, "is_enabled", return_value=True):
            for operation in ("chat", "continuation", "regeneration"):
                request.operation = operation
                await hooks.dispatch("llm_request", context, request)
        self.assertEqual(len(request.messages), len(original) + 1)
        await hooks.dispatch("llm_request", context, request)
        self.assertEqual(request.messages, original)

    def test_infinite_direct_chat_switch_remains_independent_of_prompt_switch(self):
        with patch.object(infinite, "direct_llm_enabled", return_value=True):
            self.assertTrue(infinite.direct_chat_policy(BASE).direct_reply)
        with patch.object(infinite, "direct_llm_enabled", return_value=False):
            self.assertIsNone(infinite.direct_chat_policy(BASE))

    def test_reinstall_does_not_duplicate_infinite_callbacks_or_policy(self):
        infinite.install()
        infinite.install()
        self.assertEqual(
            sum(item.callback is infinite.prepare_request for item in hooks._hooks["llm_request"].values()), 1
        )
        self.assertEqual(sum(item.callback is infinite.direct_chat_policy for item in _policies.values()), 1)


class PluginChatPipelineTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        from fxbot.chat.tools import ToolRuntime
        from fxbot.chat.service import ChatService
        from fxbot.chat.session import ChatSessionStore

        config = deepcopy(SYSTEM_DEFAULTS)
        config["chat"].update(enabled=True, rest_time_no_reply=False)
        self.enterContext(patch.object(get_manager(), "get_system", side_effect=lambda: deepcopy(config)))
        self.enterContext(patch("fxbot.chat.memory.state.is_ready", return_value=False))
        self.enterContext(patch.object(infinite, "is_enabled", return_value=True))
        self.enterContext(patch.object(infinite, "direct_llm_enabled", return_value=False))
        self.store = ChatSessionStore()
        self.service = ChatService(self.store)
        self.sender = SimpleNamespace(send=AsyncMock(return_value={"message_id": "sent"}))
        self.runtime = ToolRuntime(sender=self.sender)
        self.provider = SimpleNamespace(
            provider_id="fixture",
            get_model=lambda: "fixture-model",
            chat=AsyncMock(return_value=LLMResponse(content="final answer")),
        )

        @asynccontextmanager
        async def lease(name):
            yield self.provider

        self.enterContext(patch.object(provider_manager, "lease", lease))

    async def test_infinite_direct_mode_keeps_plain_persona_and_avoids_planner_memory(self):
        from fxbot.chat.types import ChatRequest

        request = ChatRequest(BASE, "200", None, "hello", "turn", "message", "private")
        with (
            patch.object(infinite, "direct_llm_enabled", return_value=True),
            patch("fxbot.chat.service.get_persona_text", return_value="plain persona"),
            patch("fxbot.chat.service._memory_block", AsyncMock()) as memory,
            patch("fxbot.chat.service._learning_reference", AsyncMock()) as learning,
        ):
            await self.service.process_and_send(request, self.runtime)
        memory.assert_not_awaited()
        learning.assert_not_awaited()
        messages = self.provider.chat.await_args.kwargs["messages"]
        self.assertEqual(messages[0]["content"], "plain persona")
        self.assertEqual(messages[1]["content"], infinite._PROMPT_MARKER + infinite.PROMPT_TEXT)
        self.assertIsNone(self.provider.chat.await_args.kwargs["tools"])
        self.sender.send.assert_awaited_once_with("final answer")

    async def test_streamed_planner_keeps_infinite_system_section(self):
        from fxbot.chat.types import ChatRequest
        from fxbot.chat.context import ChatContext, current_chat
        from fxbot.chat.providers.routing import TaskProvider
        from fxbot.chat.heart_flow.conversation import request_step

        async def stream(**kwargs):
            sections = [item["content"] for item in kwargs["messages"] if item["role"] == "system"]
            self.assertEqual(sections[0], "chosen persona")
            self.assertTrue(any(item.startswith(infinite._PROMPT_MARKER) for item in sections))
            yield LLMResponse(content="partial", is_stream_chunk=True)
            yield LLMResponse(content="planner result")

        self.provider.chat_stream = stream
        context = ChatContext(
            self.service, ChatRequest(BASE, "200", None, "hello", "turn", "message", "private"), self.runtime
        )
        token = current_chat.set(context)
        try:
            async with TaskProvider(["fixture"], task="planner") as provider:
                response = await request_step(
                    provider, [{"role": "system", "content": "chosen persona"}], [], stream=True
                )
        finally:
            current_chat.reset(token)
        self.assertEqual(response.content, "planner result")
        self.provider.chat.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
