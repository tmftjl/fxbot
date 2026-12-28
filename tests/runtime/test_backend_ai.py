"""Backend-AI：人格知识库、Provider 密钥、会员通知逐项结果与模型用量统计。"""

from __future__ import annotations

import unittest
from copy import deepcopy
from uuid import uuid4
from types import SimpleNamespace
from contextlib import asynccontextmanager
from unittest.mock import Mock, AsyncMock, patch

from fastapi.testclient import TestClient

from fxbot.chat import persona_knowledge
from fxbot.config import SYSTEM_DEFAULTS
from fxbot.console import auth
from fxbot.chat.types import ChatRequest
from fxbot.core import Capabilities
from fxbot.core.errors import ActionFailed
from fxbot.chat.personas import list_personas, delete_persona, save_persona_text
from fxbot.chat.providers import LLMRequest, TokenUsage, LLMResponse, JSONResponse, routing
from fxbot.console.routes import ai_providers
from fxbot.db.base_models import init_database, close_database
from fxbot.runtime.server import create_app
from fxbot.membership.guard import membership_guard
from fxbot.runtime.settings import Settings
from fxbot.chat.trace_context import bind_turn, unbind_turn
from fxbot.membership.service import membership_service
from fxbot.chat.replyer.prompt import build_persona_text


class _PersonaFixture:
    """为测试创建独立人格文件并在结束时清理。"""

    def _make_persona(self) -> str:
        key = f"backend_ai_{uuid4().hex[:10]}"
        save_persona_text(key, "# 人格特征\n这是测试人格。", overwrite=False)
        return key

    def _drop_persona(self, key: str) -> None:
        try:
            delete_persona(key)
        except ValueError:
            pass


class KnowledgeServiceTests(_PersonaFixture, unittest.IsolatedAsyncioTestCase):
    """存储、计数、清空、人格隔离和真实检索接入。"""

    async def asyncSetUp(self) -> None:
        self.persona_a = self._make_persona()
        self.persona_b = self._make_persona()
        await init_database()
        self.addAsyncCleanup(close_database)
        self.addAsyncCleanup(self._cleanup)

    async def _cleanup(self) -> None:
        await persona_knowledge.clear(self.persona_a)
        await persona_knowledge.clear(self.persona_b)
        self._drop_persona(self.persona_a)
        self._drop_persona(self.persona_b)

    async def test_import_stats_clear_and_persona_isolation(self) -> None:
        self.assertEqual(await persona_knowledge.count(self.persona_a), 0)
        total_a = await persona_knowledge.add_text(
            self.persona_a, "道馆等级提升需要挑战馆主。\n馆主每天重置一次。", source="test"
        )
        total_b = await persona_knowledge.add_text(self.persona_b, "天气晴朗适合钓鱼。")
        self.assertGreater(total_a, 0)
        self.assertGreater(total_b, 0)

        # 两个人格互不影响
        self.assertEqual(await persona_knowledge.count(self.persona_a), total_a)
        self.assertEqual(await persona_knowledge.count(self.persona_b), total_b)
        self.assertTrue(persona_knowledge.search(self.persona_a, "道馆怎么升级"))
        self.assertEqual(persona_knowledge.search(self.persona_a, "天气钓鱼"), [])
        self.assertTrue(persona_knowledge.search(self.persona_b, "天气钓鱼"))

        removed = await persona_knowledge.clear(self.persona_a)
        self.assertEqual(removed, total_a)
        self.assertEqual(await persona_knowledge.count(self.persona_a), 0)
        self.assertEqual(await persona_knowledge.count(self.persona_b), total_b)
        # 清空知识不删除人格文件
        self.assertIn(self.persona_a, list_personas())

    async def test_retrieved_knowledge_reaches_reply_prompt(self) -> None:
        await persona_knowledge.add_text(self.persona_a, "道馆等级提升需要挑战馆主并积累经验。")
        block = persona_knowledge.persona_knowledge_block(self.persona_a, "道馆怎么升级")
        self.assertIn("[人格知识库]", block)
        self.assertIn("道馆等级提升", block)

        request = ChatRequest(
            "test:bot:private:user",
            "user",
            None,
            "道馆怎么升级",
            "turn",
            "dedupe",
            "private",
        )
        request.metadata["persona_name"] = self.persona_a
        chat_cfg = deepcopy(SYSTEM_DEFAULTS)["chat"]
        _, prompt_text = build_persona_text(request, chat_cfg, chat_cfg.get("behavior") or {})
        self.assertIn("道馆等级提升需要挑战馆主", prompt_text)

        # 规划器提示词保持精简，不注入知识库
        request.metadata["planner_loop"] = True
        _, planner_text = build_persona_text(request, chat_cfg, chat_cfg.get("behavior") or {})
        self.assertNotIn("道馆等级提升需要挑战馆主", planner_text)

    async def test_retrieval_failure_does_not_break_chat_prompt(self) -> None:
        with patch.object(persona_knowledge, "search", side_effect=RuntimeError("db unavailable")):
            self.assertEqual(persona_knowledge.persona_knowledge_block(self.persona_a, "道馆"), "")
            request = ChatRequest(
                "test:bot:private:user", "user", None, "道馆怎么升级", "turn", "dedupe", "private"
            )
            request.metadata["persona_name"] = self.persona_a
            chat_cfg = deepcopy(SYSTEM_DEFAULTS)["chat"]
            _, prompt_text = build_persona_text(request, chat_cfg, chat_cfg.get("behavior") or {})
        self.assertIn("测试人格", prompt_text)


class KnowledgeRouteTests(_PersonaFixture, unittest.TestCase):
    """控制台知识库接口形状与错误边界；存储故障映射为 503。"""

    def setUp(self) -> None:
        self.persona = self._make_persona()
        self.addCleanup(self._drop_persona, self.persona)
        self.app = create_app(Settings("test-only"))
        self.client = self.enterContext(TestClient(self.app, raise_server_exceptions=False))
        self.enterContext(patch.object(auth, "get_console_token", return_value="console-only"))
        self.headers = {"authorization": "Bearer console-only"}

    def test_import_stats_clear_shape(self) -> None:
        stats = self.client.get(f"/fxbot/ai_chat/knowledge/{self.persona}/stats", headers=self.headers)
        self.assertEqual(stats.json(), {"persona_name": self.persona, "count": 0})

        imported = self.client.post(
            f"/fxbot/ai_chat/knowledge/{self.persona}/text",
            headers=self.headers,
            json={"text": "知识片段内容", "source": "webui_import"},
        )
        self.assertEqual(imported.status_code, 200, imported.text)
        body = imported.json()
        self.assertTrue(body["success"])
        self.assertGreater(body["count"], 0)
        self.assertIsInstance(body["message"], str)

        cleared = self.client.delete(f"/fxbot/ai_chat/knowledge/{self.persona}", headers=self.headers)
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json()["success"], True)
        self.assertEqual(
            self.client.get(f"/fxbot/ai_chat/knowledge/{self.persona}/stats", headers=self.headers).json()["count"],
            0,
        )

    def test_missing_persona_and_invalid_text(self) -> None:
        self.assertEqual(
            self.client.get("/fxbot/ai_chat/knowledge/no-such-persona/stats", headers=self.headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/fxbot/ai_chat/knowledge/no-such-persona/text", headers=self.headers, json={"text": "x"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete("/fxbot/ai_chat/knowledge/no-such-persona", headers=self.headers).status_code,
            404,
        )
        empty = self.client.post(
            f"/fxbot/ai_chat/knowledge/{self.persona}/text", headers=self.headers, json={"text": "   "}
        )
        self.assertEqual(empty.status_code, 400)
        too_long = self.client.post(
            f"/fxbot/ai_chat/knowledge/{self.persona}/text",
            headers=self.headers,
            json={"text": "a" * (persona_knowledge.MAX_TEXT_CHARS + 1)},
        )
        self.assertEqual(too_long.status_code, 400)

    def test_storage_unavailable_returns_503(self) -> None:
        with patch.object(persona_knowledge, "count", AsyncMock(side_effect=RuntimeError("db down"))):
            response = self.client.get(f"/fxbot/ai_chat/knowledge/{self.persona}/stats", headers=self.headers)
        self.assertEqual(response.status_code, 503)
        with patch.object(persona_knowledge, "add_text", AsyncMock(side_effect=RuntimeError("db down"))):
            response = self.client.post(
                f"/fxbot/ai_chat/knowledge/{self.persona}/text", headers=self.headers, json={"text": "x"}
            )
        self.assertEqual(response.status_code, 503)
        with patch.object(persona_knowledge, "clear", AsyncMock(side_effect=RuntimeError("db down"))):
            response = self.client.delete(f"/fxbot/ai_chat/knowledge/{self.persona}", headers=self.headers)
        self.assertEqual(response.status_code, 503)


class ProviderSecretTests(unittest.IsolatedAsyncioTestCase):
    """Provider 列表不回显原始密钥；编辑省略或提交掩码时保留原值。"""

    def setUp(self) -> None:
        self.chat = {
            "provider": "p1",
            "vendors": {
                "v1": {
                    "type": "openai",
                    "base_url": "https://api.example.com/v1",
                    "api_key": "sk-existing-secret",
                }
            },
            "models": {
                "p1": {
                    "vendor": "v1",
                    "provider_type": "chat",
                    "model": "gpt-test",
                    "timeout": 30,
                }
            },
            "providers": {},
        }

    async def test_provider_list_masks_raw_key(self) -> None:
        with patch.object(ai_providers, "_chat_config", return_value=self.chat):
            result = await ai_providers.get_ai_providers()
        provider = result["data"]["providers"][0]
        self.assertNotIn("api_key", provider)
        self.assertTrue(provider["has_api_key"])
        self.assertNotIn("sk-existing-secret", str(result))

    async def test_update_without_key_keeps_existing_secret(self) -> None:
        payload = {"type": "openai", "base_url": "https://api.example.com/v1"}
        saved: dict = {}
        with (
            patch.object(ai_providers, "_chat_config", return_value=deepcopy(self.chat)),
            patch.object(ai_providers, "_save_chat", side_effect=lambda value: saved.update(value)),
        ):
            result = await ai_providers.update_ai_vendor("v1", dict(payload))
        self.assertTrue(result["success"])
        self.assertEqual(saved["vendors"]["v1"]["api_key"], "sk-existing-secret")

    async def test_update_with_masked_placeholder_keeps_existing_secret(self) -> None:
        payload = {"type": "openai", "base_url": "https://api.example.com/v1", "api_key": "******"}
        saved: dict = {}
        with (
            patch.object(ai_providers, "_chat_config", return_value=deepcopy(self.chat)),
            patch.object(ai_providers, "_save_chat", side_effect=lambda value: saved.update(value)),
        ):
            result = await ai_providers.update_ai_vendor("v1", dict(payload))
        self.assertTrue(result["success"])
        self.assertEqual(saved["vendors"]["v1"]["api_key"], "sk-existing-secret")

    async def test_update_with_new_key_replaces_secret(self) -> None:
        payload = {"type": "openai", "base_url": "https://api.example.com/v1", "api_key": "sk-new-secret"}
        saved: dict = {}
        with (
            patch.object(ai_providers, "_chat_config", return_value=deepcopy(self.chat)),
            patch.object(ai_providers, "_save_chat", side_effect=lambda value: saved.update(value)),
        ):
            result = await ai_providers.update_ai_vendor("v1", dict(payload))
        self.assertTrue(result["success"])
        self.assertEqual(saved["vendors"]["v1"]["api_key"], "sk-new-secret")

    async def test_vendor_and_model_crud(self) -> None:
        chat = deepcopy(self.chat)
        chat["vendors"] = {}
        chat["models"] = {}
        chat["provider"] = ""
        saved: dict = {}

        def save(value: dict) -> None:
            saved.clear()
            saved.update(deepcopy(value))

        with (
            patch.object(ai_providers, "_chat_config", side_effect=lambda: deepcopy(chat)),
            patch.object(ai_providers, "_save_chat", side_effect=save),
        ):
            vendor = await ai_providers.create_ai_vendor(
                {"name": "DeepSeek", "type": "openai", "base_url": "https://api.deepseek.com", "api_key": "sk-1"}
            )
            self.assertTrue(vendor["success"], vendor)
            chat.clear()
            chat.update(saved)
            first = await ai_providers.create_ai_model(
                {"name": "ds-chat", "vendor": "DeepSeek", "provider_type": "chat", "model": "deepseek-chat", "timeout": 30}
            )
            self.assertTrue(first["success"], first)
            chat.clear()
            chat.update(saved)
            second = await ai_providers.create_ai_model(
                {"name": "ds-embed", "vendor": "DeepSeek", "provider_type": "embedding", "model": "deepseek-embed"}
            )
            self.assertTrue(second["success"], second)
            chat.clear()
            chat.update(saved)
        self.assertEqual(set(saved["vendors"]), {"DeepSeek"})
        self.assertEqual(set(saved["models"]), {"ds-chat", "ds-embed"})
        self.assertEqual(saved["provider"], "ds-chat")
        with patch.object(ai_providers, "_chat_config", return_value=deepcopy(saved)):
            listed = await ai_providers.get_ai_providers()
        data = listed["data"]
        self.assertEqual(len(data["vendors"]), 1)
        self.assertEqual(data["vendors"][0]["model_count"], 2)
        self.assertEqual({item["name"] for item in data["providers"]}, {"ds-chat", "ds-embed"})
        self.assertEqual(data["providers"][0]["vendor"], "DeepSeek")
        self.assertNotIn("sk-1", str(listed))


class NotifyItemsTests(unittest.TestCase):
    """批量通知逐项结果独立，失败不重投，且不修改会员状态。"""

    def setUp(self) -> None:
        self.app = create_app(Settings("test-only"))
        self.client = self.enterContext(TestClient(self.app, raise_server_exceptions=False))
        self.enterContext(patch.object(auth, "get_console_token", return_value="console-only"))
        self.headers = {"authorization": "Bearer console-only"}

    def test_items_report_each_group_and_do_not_mutate_membership(self) -> None:
        attempts: list[str] = []
        request_id = str(uuid4())

        async def send(target, message):
            attempts.append(target.target_id)
            if target.target_id == "2":
                raise ActionFailed("upstream detail must not leak")
            return {"message_id": f"m-{target.target_id}"}

        bot = SimpleNamespace(
            platform="onebot11", bot_id="100", send=AsyncMock(side_effect=send), capabilities=Capabilities()
        )
        self.client.portal.call(lambda: self.app.state.runtime.register(bot, close=AsyncMock()))
        records = {
            "onebot11:100:group:1": SimpleNamespace(group_id="onebot11:100:group:1"),
            "onebot11:100:group:2": SimpleNamespace(group_id="onebot11:100:group:2"),
            "onebot11:200:group:3": SimpleNamespace(group_id="onebot11:200:group:3"),
        }
        with (
            patch.object(membership_service, "get_group", side_effect=lambda key: records.get(key)),
            patch.object(membership_service, "delete_group", AsyncMock()) as delete_group,
            patch.object(membership_service, "extend_group", AsyncMock()) as extend_group,
            patch.object(membership_service, "upsert_group", AsyncMock()) as upsert_group,
            patch.object(membership_guard, "invalidate", Mock()) as invalidate,
        ):
            response = self.client.post(
                "/fxbot/membership/notify",
                headers=self.headers,
                json={
                    "request_id": request_id,
                    "group_ids": [
                        "onebot11:100:group:1",
                        "onebot11:100:group:2",
                        "onebot11:200:group:3",
                        "missing",
                    ],
                    "text": "notice",
                },
            )
            async def finish_task():
                task = self.app.state.notify_store.active.get(request_id)
                if task is not None:
                    await task
            self.client.portal.call(finish_task)
            response = self.client.get(f"/fxbot/membership/notify/{request_id}", headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        body = response.json()
        self.assertEqual(body["sent"], 1)
        self.assertEqual(body["failed"], 3)
        self.assertEqual(
            body["items"],
            [
                {"group_id": "onebot11:100:group:1", "status": "succeeded", "success": True, "error": None},
                {"group_id": "onebot11:100:group:2", "status": "failed", "success": False, "error": "平台拒绝发送"},
                {"group_id": "onebot11:200:group:3", "status": "failed", "success": False, "error": "托管 Bot 不在线"},
                {"group_id": "missing", "status": "failed", "success": False, "error": "群记录不存在"},
            ],
        )
        self.assertEqual(attempts, ["1", "2"])  # 失败群只尝试一次，不自动重投
        delete_group.assert_not_called()
        extend_group.assert_not_called()
        upsert_group.assert_not_called()
        invalidate.assert_not_called()


class ModelUsageRecordingTests(unittest.IsolatedAsyncioTestCase):
    """TaskProvider 的每次上游尝试都写入模型调用明细。"""

    def setUp(self) -> None:
        self.provider = SimpleNamespace(
            provider_id="fake",
            get_model=lambda: "model-x",
            chat=AsyncMock(
                return_value=LLMResponse(content="ok", usage=TokenUsage(prompt_tokens=10, completion_tokens=5))
            ),
        )

        @asynccontextmanager
        async def lease(name: str):
            yield self.provider

        self.enterContext(patch.object(routing.provider_manager, "lease", lease))
        self.record = self.enterContext(patch.object(routing, "record_model_usage", return_value=True))
        self.enterContext(patch.object(routing, "record_model_call", return_value=""))

    async def test_chat_records_tokens_latency_and_tenant(self) -> None:
        token = bind_turn("tenant-session", "turn-1")
        try:
            async with routing.TaskProvider(["fake"], task="reply") as provider:
                response = await provider.chat(messages=[{"role": "user", "content": "hi"}], temperature=0.2)
        finally:
            unbind_turn(token)
        self.assertEqual(response.content, "ok")
        self.record.assert_called_once()
        call = self.record.call_args.kwargs
        self.assertEqual(call["task_name"], "reply")
        self.assertEqual(call["provider"], "fake")
        self.assertEqual(call["model"], "model-x")
        self.assertEqual(call["tenant"], "tenant-session")
        self.assertTrue(call["success"])
        self.assertEqual(call["error"], "")
        self.assertIsInstance(call["latency_ms"], int)
        self.assertGreaterEqual(call["latency_ms"], 0)
        self.assertEqual(call["response"].usage.prompt_tokens, 10)
        self.assertEqual(call["response"].usage.completion_tokens, 5)

    async def test_each_attempt_gets_unique_call_id(self) -> None:
        async with routing.TaskProvider(["fake"], task="reply") as provider:
            await provider.chat(messages=[])
            await provider.chat(messages=[])
        call_ids = [call.kwargs["call_id"] for call in self.record.call_args_list]
        self.assertEqual(len(call_ids), 2)
        self.assertEqual(len(set(call_ids)), 2)

    async def test_failed_attempt_is_recorded_and_raised(self) -> None:
        self.provider.chat = AsyncMock(side_effect=RuntimeError("upstream boom"))
        with self.assertRaises(RuntimeError):
            async with routing.TaskProvider(["fake"], task="reply") as provider:
                await provider.chat(messages=[])
        call = self.record.call_args.kwargs
        self.assertFalse(call["success"])
        self.assertIn("RuntimeError", call["error"])

    async def test_stats_failure_never_breaks_model_call(self) -> None:
        self.record.side_effect = RuntimeError("stats unavailable")
        async with routing.TaskProvider(["fake"], task="reply") as provider:
            response = await provider.chat(messages=[])
        self.assertEqual(response.content, "ok")

    async def test_chat_json_records_usage(self) -> None:
        structured = JSONResponse(
            data={"answer": 1},
            response=LLMResponse(content='{"answer": 1}', usage=TokenUsage(prompt_tokens=4, completion_tokens=2)),
        )
        self.provider.chat_json = AsyncMock(return_value=structured)
        async with routing.TaskProvider(["fake"], task="planner") as provider:
            result = await provider.chat_json(messages=[])
        self.assertEqual(result.data, {"answer": 1})
        call = self.record.call_args.kwargs
        self.assertEqual(call["task_name"], "planner")
        self.assertEqual(call["response"].usage.prompt_tokens, 4)

    async def test_chat_continuation_records_usage(self) -> None:
        request = LLMRequest(
            messages=[{"role": "user", "content": "hi"}],
            model="model-x",
            provider_id="fake",
            timeout=5,
        )
        previous = LLMResponse(content="prev", provider_data={"_provider_id": "fake"}, request=request)
        self.provider.chat_continuation = AsyncMock(
            return_value=LLMResponse(content="cont", usage=TokenUsage(prompt_tokens=6, completion_tokens=3))
        )
        async with routing.TaskProvider(["fake"], task="reply") as provider:
            response = await provider.chat_continuation(previous=previous, _request=request)
        self.assertEqual(response.content, "cont")
        call = self.record.call_args.kwargs
        self.assertTrue(call["success"])
        self.assertEqual(call["response"].usage.prompt_tokens, 6)

    async def test_chat_stream_records_single_attempt(self) -> None:
        async def stream():
            yield LLMResponse(content="he", is_stream_chunk=True)
            yield LLMResponse(content="hello", usage=TokenUsage(prompt_tokens=3, completion_tokens=1))

        self.provider.chat_stream = lambda *args, **kwargs: stream()
        chunks = []
        async with routing.TaskProvider(["fake"], task="reply") as provider:
            async for response in provider.chat_stream(messages=[]):
                chunks.append(response.content)
        self.assertEqual(chunks, ["he", "hello"])
        self.record.assert_called_once()
        call = self.record.call_args.kwargs
        self.assertTrue(call["success"])
        self.assertEqual(call["response"].usage.prompt_tokens, 3)
