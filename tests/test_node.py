#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Node 节点执行器单元测试（Pytest + pytest-asyncio）

覆盖：
  - Markdown 节点：构造输入 → 调 AI → 存原始字符串到 ctx
  - JSON 节点：构造输入 → 调 AI → safe_loads 解析 → Schema 校验 → 存到 ctx
  - 条件跳过：condition(ctx)==False → 直接返回
  - 异常路径：空输入、AI 失败、响应 None、JSON 解析失败
  - Token 统计：usage_info 正确累加
"""
import json
from unittest.mock import AsyncMock, Mock, patch

import pytest

from core.context import Context
from core.node import Node
from utils.exceptions import NodeExecutionError, SchemaValidationError


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture
def ctx():
    """构造带 task_id 和 token_stats 的 Context"""
    c = Context({
        "task": "用户登录功能：用户名+密码登录",
        "task_id": "test-task-123",
        "token_stats": Mock(),
    })
    return c


@pytest.fixture
def mock_agent():
    agent = Mock()
    agent.run = AsyncMock()
    return agent


@pytest.fixture
def sample_input_fn():
    """简单 input_fn：直接返回 ctx['task']"""
    return lambda c: c["task"]


@pytest.fixture
def success_result():
    """模拟 AI 返回的成功结果"""
    r = Mock()
    r.text = "# 需求分析\n| ID | 模块 |"
    return r


# ============================================================
# Markdown 节点 (output_format="md")
# ============================================================

class TestNodeMarkdown:
    """output_format='md' 的节点"""

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_basic_markdown_flow(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """标准 Markdown 节点：输入 → AI → 存到 ctx"""
        fake_result = Mock()
        fake_result.text = "# 需求分析\n| M1 | 登录模块 | P0 |"
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = {"prompt_tokens": 100, "completion_tokens": 50}
        mock_extract_counts.return_value = (100, 50)

        node = Node(
            name="requirement", agent=mock_agent,
            input_fn=sample_input_fn, output_key="requirement",
            output_format="md"
        )
        result_ctx = await node.run(ctx)

        # 输出存入 context
        assert result_ctx["requirement"] == fake_result.text
        # run_with_retry 被调用
        mock_run_retry.assert_called_once()
        # token 统计被累加
        ctx["token_stats"].add.assert_called_once()
        # 节点状态标记为 completed
        mock_update_status.assert_called()
        completed_call = mock_update_status.call_args_list[-1]
        assert completed_call.args[:3] == ("test-task-123", "requirement", "completed")

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_markdown_empty_output_uses_default(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """Markdown 节点 AI 返回空字符串 → 使用默认值而非报错"""
        fake_result = Mock()
        fake_result.text = ""
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        node = Node(
            name="requirement", agent=mock_agent,
            input_fn=sample_input_fn, output_key="requirement",
            output_format="md"
        )
        result_ctx = await node.run(ctx)

        assert "未生成分析内容" in result_ctx["requirement"]  # 默认值
        mock_update_status.assert_called()

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_markdown_empty_input_raises(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """Markdown 节点 input_fn 返回空 → 抛 NodeExecutionError"""
        node = Node(
            name="testcase", agent=mock_agent,
            input_fn=lambda c: "",  # 返回空字符串
            output_key="testcase", output_format="md"
        )
        with pytest.raises(NodeExecutionError, match="输入为空"):
            await node.run(ctx)

        mock_run_retry.assert_not_called()  # 没到 AI 调用那一步


# ============================================================
# JSON 节点 (output_format="json")
# ============================================================

class TestNodeJson:
    """output_format='json' 的节点"""

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    @patch("core.node.safe_loads")
    async def test_json_basic_flow(
        self, mock_safe_loads, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """标准 JSON 节点：输入 → AI → parse → 存到 ctx"""
        fake_result = Mock()
        fake_result.text = '{"testcases": [{"id": "TC001"}]}'
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = {"prompt_tokens": 200, "completion_tokens": 100}
        mock_extract_counts.return_value = (200, 100)
        mock_safe_loads.return_value = {"testcases": [{"id": "TC001"}]}
        # token_stats.get_node_usage() 被 json.dumps 序列化，需要返回可序列化对象
        ctx["token_stats"].get_node_usage.return_value = {"input": 200, "output": 100, "total": 300}

        node = Node(
            name="gap", agent=mock_agent,
            input_fn=lambda c: c["task"], output_key="final_cases",
            output_format="json",
            schema={"type": "object"}
        )
        result_ctx = await node.run(ctx)

        # 输出是解析后的 dict，不是字符串
        assert result_ctx["final_cases"] == {"testcases": [{"id": "TC001"}]}
        mock_safe_loads.assert_called_once_with(fake_result.text)

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_json_empty_output_raises(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """JSON 节点 AI 返回空字符串 → 抛异常（不像 Markdown 那样宽容）"""
        fake_result = Mock()
        fake_result.text = ""
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        node = Node(
            name="gap", agent=mock_agent,
            input_fn=lambda c: c["task"], output_key="final_cases",
            output_format="json"
        )
        with pytest.raises(NodeExecutionError, match="JSON输出为空"):
            await node.run(ctx)

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    @patch("core.node.safe_loads")
    async def test_json_parse_failure_raises(
        self, mock_safe_loads, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """safe_loads 解析失败 → 抛 NodeExecutionError"""
        fake_result = Mock()
        fake_result.text = "not valid json {{{"
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)
        mock_safe_loads.side_effect = Exception("JSON parse error")

        node = Node(
            name="gap", agent=mock_agent,
            input_fn=lambda c: c["task"], output_key="final_cases",
            output_format="json"
        )
        with pytest.raises(NodeExecutionError, match="JSON解析失败"):
            await node.run(ctx)

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    @patch("core.node.validate_schema")
    @patch("core.node.safe_loads")
    async def test_schema_validation_applied(
        self, mock_safe_loads, mock_validate_schema,
        mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """有 schema 配置时：先 safe_loads 再 validate_schema"""
        parsed = {"testcases": []}
        mock_safe_loads.return_value = parsed
        mock_validate_schema.return_value = parsed
        fake_result = Mock()
        fake_result.text = '{"testcases": []}'
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        node = Node(
            name="gap", agent=mock_agent,
            input_fn=lambda c: c["task"], output_key="final_cases",
            output_format="json",
            schema={"type": "object", "required": ["testcases"]}
        )
        await node.run(ctx)

        mock_safe_loads.assert_called_once()
        mock_validate_schema.assert_called_once_with(parsed, node.schema)

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    @patch("core.node.validate_schema")
    @patch("core.node.safe_loads")
    async def test_schema_validation_failure(
        self, mock_safe_loads, mock_validate_schema,
        mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """Schema 校验失败 → 向上抛 SchemaValidationError"""
        mock_safe_loads.return_value = {"wrong_field": 1}
        mock_validate_schema.side_effect = SchemaValidationError("缺少 testcases")
        fake_result = Mock()
        fake_result.text = '{"wrong_field": 1}'
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        node = Node(
            name="gap", agent=mock_agent,
            input_fn=lambda c: c["task"], output_key="final_cases",
            output_format="json",
            schema={"type": "object"}
        )
        with pytest.raises(SchemaValidationError):
            await node.run(ctx)


# ============================================================
# 条件判断
# ============================================================

class TestNodeCondition:
    """condition 参数"""

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    async def test_condition_false_skips_node(
        self, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """condition 返回 False → 跳过节点，不调 AI，不建新 client"""
        node = Node(
            name="gap", agent=mock_agent,
            input_fn=sample_input_fn, output_key="final_cases",
            output_format="json",
            condition=lambda c: False  # 永远跳过
        )
        result_ctx = await node.run(ctx)

        # ctx 原样返回，没有写 output_key
        assert "final_cases" not in result_ctx
        # 跳过了，状态不会标记为 running
        # 注：update_node_status 只在该 condition 时不会被调用 running/completed

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_condition_true_executes_normally(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent
    ):
        """condition 返回 True → 正常执行"""
        fake_result = Mock()
        fake_result.text = "# result"
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        node = Node(
            name="gap", agent=mock_agent,
            input_fn=lambda c: c["task"], output_key="final_cases",
            output_format="md",
            condition=lambda c: True
        )
        result_ctx = await node.run(ctx)
        assert result_ctx["final_cases"] == "# result"


# ============================================================
# AI 调用失败
# ============================================================

class TestNodeFailure:
    """AI 调用异常"""

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    async def test_agent_failure_raises(
        self, mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """run_with_retry 全部失败 → NodeExecutionError 向上抛"""
        mock_run_retry.side_effect = RuntimeError("API 500 error")

        node = Node(
            name="requirement", agent=mock_agent,
            input_fn=sample_input_fn, output_key="requirement",
            output_format="md"
        )
        with pytest.raises(NodeExecutionError, match="多次重试仍失败"):
            await node.run(ctx)

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    async def test_null_response_raises(
        self, mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """AI 返回 result.text = None → 抛异常"""
        fake_result = Mock()
        fake_result.text = None
        mock_run_retry.return_value = fake_result

        node = Node(
            name="requirement", agent=mock_agent,
            input_fn=sample_input_fn, output_key="requirement",
            output_format="md"
        )
        with pytest.raises(NodeExecutionError, match="响应为 None"):
            await node.run(ctx)


# ============================================================
# Token 统计
# ============================================================

class TestNodeTokenStats:
    """Token 使用量统计"""

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_no_usage_info_still_ensures_node(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """即使没有 usage_info，ensure_node 也被调用了"""
        fake_result = Mock()
        fake_result.text = "# result"
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = None  # 无 usage

        node = Node(
            name="testcase", agent=mock_agent,
            input_fn=sample_input_fn, output_key="testcase",
            output_format="md"
        )
        await node.run(ctx)

        ctx["token_stats"].ensure_node.assert_called_with("testcase")
        # add 不应该被调用（因为没有 usage）
        ctx["token_stats"].add.assert_not_called()

    @patch("core.node.update_node_status")
    @patch("core.node.insert_log")
    @patch("core.node.run_with_retry")
    @patch("core.node.extract_usage_info")
    @patch("core.node.extract_token_counts")
    async def test_with_usage_info_correctly_updates(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_insert_log, mock_update_status,
        ctx, mock_agent, sample_input_fn
    ):
        """有 usage_info 时 Token 统计正确累加"""
        fake_result = Mock()
        fake_result.text = "# result"
        mock_run_retry.return_value = fake_result
        mock_extract_usage.return_value = {"prompt_tokens": 300, "completion_tokens": 150}
        mock_extract_counts.return_value = (300, 150)

        node = Node(
            name="review", agent=mock_agent,
            input_fn=sample_input_fn, output_key="review",
            output_format="md"
        )
        await node.run(ctx)

        ctx["token_stats"].ensure_node.assert_called_with("review")
        ctx["token_stats"].add.assert_called_once_with("review", {
            "input_token_count": 300,
            "output_token_count": 150,
            "total_token_count": 450,
        })
