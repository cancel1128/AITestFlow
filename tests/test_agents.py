#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agents 层单元测试（Pytest）

覆盖：
  - _get_client(): 缓存命中/未命中、model_id 隔离、缓存淘汰
  - build_agent(): Agent 装配正确性
  - build_agents(): 批量创建 + model_configs 注入
"""
import pytest
from unittest.mock import Mock, patch, MagicMock

from agents.base import _get_client, build_agent, build_agents, _client_cache, _MAX_CACHE_SIZE
from agents.prompts import BASE_PROMPT


# ============================================================
# Fixtures：每个测试前清空全局缓存，避免测试间互相污染
# ============================================================

@pytest.fixture(autouse=True)
def clear_cache():
    """每个测试前后清空 _client_cache"""
    _client_cache.clear()
    yield
    _client_cache.clear()


@pytest.fixture
def mock_client_cls():
    """Mock OpenAIChatClient，避免真实 API 连接"""
    with patch("agents.base.OpenAIChatClient") as mock_cls:
        yield mock_cls


@pytest.fixture
def sample_provider():
    """构造一个假的 SkillsProvider"""
    return Mock()


# ============================================================
# _get_client 测试
# ============================================================

class TestGetClient:
    """_get_client 缓存逻辑"""

    def test_first_call_creates_new_client(self, mock_client_cls):
        """首次调用：创建新 client 并存入缓存"""
        mock_client = Mock()
        mock_client_cls.return_value = mock_client

        result = _get_client()

        mock_client_cls.assert_called_once()
        assert result is mock_client
        assert _client_cache["__default__"] is mock_client

    def test_second_call_returns_cached_client(self, mock_client_cls):
        """同 model_id 第二次调用：直接返回缓存，不新建"""
        mock_client = Mock()
        mock_client_cls.return_value = mock_client

        r1 = _get_client()
        r2 = _get_client()

        assert r1 is r2
        # OpenAIChatClient 只应被构造一次
        assert mock_client_cls.call_count == 1

    def test_different_model_ids_create_different_clients(self, mock_client_cls):
        """不同 model_id 返回不同的 client 实例"""
        client_a = Mock()
        client_b = Mock()
        mock_client_cls.side_effect = [client_a, client_b]

        r_a = _get_client("deepseek-chat")
        r_b = _get_client("gpt-4o")

        assert r_a is client_a
        assert r_b is client_b
        assert r_a is not r_b
        assert _client_cache["deepseek-chat"] is client_a
        assert _client_cache["gpt-4o"] is client_b

    def test_none_model_id_uses_default_key(self, mock_client_cls):
        """model_id=None → key 为 __default__"""
        mock_client = Mock()
        mock_client_cls.return_value = mock_client

        _get_client(None)

        assert "__default__" in _client_cache
        assert _client_cache["__default__"] is mock_client

    def test_cache_exceeds_max_size_evicts_oldest(self, mock_client_cls):
        """缓存超上限（>32）时删除最早插入的 key"""
        clients = [Mock() for _ in range(33)]
        mock_client_cls.side_effect = clients

        # 填满 32 个
        for i in range(32):
            _get_client(f"model_{i}")

        assert len(_client_cache) == 32

        # 第 33 个触发淘汰
        _get_client("model_32")

        assert len(_client_cache) == 32
        assert "model_0" not in _client_cache   # 最早插入的被淘汰
        assert "model_32" in _client_cache       # 新 key 存进去了


# ============================================================
# build_agent 测试
# ============================================================

class TestBuildAgent:
    """build_agent 装配逻辑"""

    @patch("agents.base._get_client")
    @patch("agents.base.Agent")
    def test_build_agent_assembles_correctly(self, mock_agent_cls, mock_get_client, sample_provider):
        """验证 build_agent 把各部分正确装配到 Agent"""
        mock_client = Mock()
        mock_get_client.return_value = mock_client
        mock_agent = Mock()
        mock_agent_cls.return_value = mock_agent

        result = build_agent(sample_provider)

        # Agent 被创建了
        mock_agent_cls.assert_called_once_with(
            client=mock_client,
            name="TestAgent",
            instructions=BASE_PROMPT,
            context_providers=[sample_provider],
        )
        assert result is mock_agent

    @patch("agents.base._get_client")
    @patch("agents.base.Agent")
    def test_build_agent_passes_model_id(self, mock_agent_cls, mock_get_client, sample_provider):
        """传入 model_id 时应传递给 _get_client"""
        build_agent(sample_provider, model_id="gpt-4o")

        mock_get_client.assert_called_once_with("gpt-4o")

    @patch("agents.base._get_client")
    @patch("agents.base.Agent")
    def test_build_agent_no_model_id_calls_get_client_with_none(self, mock_agent_cls, mock_get_client, sample_provider):
        """不传 model_id 时 _get_client 收到 None"""
        build_agent(sample_provider)

        mock_get_client.assert_called_once_with(None)


# ============================================================
# build_agents 测试
# ============================================================

class TestBuildAgents:
    """build_agents 批量创建"""

    @patch("agents.base._get_client")
    @patch("agents.base.Agent")
    def test_batch_creates_all_agents(self, mock_agent_cls, mock_get_client):
        """批量创建：每个 provider 创建一个 Agent"""
        providers = {
            "requirement": Mock(),
            "testpoint": Mock(),
            "testcase": Mock(),
        }
        mock_client = Mock()
        mock_get_client.return_value = mock_client

        # 每个 Agent mock 返回不同对象
        agents_mock = [Mock(), Mock(), Mock()]
        mock_agent_cls.side_effect = agents_mock

        result = build_agents(providers)

        assert len(result) == 3
        assert list(result.keys()) == ["requirement", "testpoint", "testcase"]
        assert result["requirement"] is agents_mock[0]
        assert mock_agent_cls.call_count == 3

    @patch("agents.base._get_client")
    @patch("agents.base.Agent")
    def test_batch_with_model_configs(self, mock_agent_cls, mock_get_client):
        """有 model_configs 时：特定节点用指定模型"""
        providers = {
            "requirement": Mock(),
            "review": Mock(),
        }
        model_configs = {
            "review": {"model_id": "gpt-4o"},
        }

        build_agents(providers, model_configs)

        # review 节点应用 gpt-4o，requirement 节点用 None（默认）
        assert mock_get_client.call_count == 2
        # 第一次调用：requirement → None
        # 第二次调用：review → "gpt-4o"
        call_args = [call[0][0] for call in mock_get_client.call_args_list]
        assert None in call_args
        assert "gpt-4o" in call_args

    @patch("agents.base._get_client")
    @patch("agents.base.Agent")
    def test_batch_empty_providers(self, mock_agent_cls, mock_get_client):
        """空 providers → 返回空字典"""
        result = build_agents({})

        assert result == {}
        mock_agent_cls.assert_not_called()
        mock_get_client.assert_not_called()
