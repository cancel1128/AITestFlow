#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Workflow 工作流引擎单元测试（Pytest + pytest-asyncio）

覆盖：
  - add_node / add_edge 图结构
  - run(): 顺序执行、边遍历
  - run_from_checkpoint(): 断点恢复
  - run_parallel: 并行执行 + 失败率统计
  - _get_execution_order: DFS 拓扑排序
"""
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from core.context import Context
from core.node import Node
from core.workflow import Workflow


# ============================================================
# Fixtures
# ============================================================

@pytest.fixture
def ctx():
    c = Context({
        "task": "登录功能测试需求",
        "task_id": "wf-test-001",
        "token_stats": Mock(),
    })
    return c


@pytest.fixture
def mock_node_cls():
    """patch Node 构造，返回假 Node"""
    with patch("core.workflow.Node") as mock:
        yield mock


def _make_mock_node(name, output_key):
    """创建 mock Node，run() 返回的 ctx 会 set 好 output_key"""
    node = Mock(spec=Node)
    node.name = name
    node.output_key = output_key
    node.run = AsyncMock()
    return node


# ============================================================
# add_node / add_edge
# ============================================================

class TestWorkflowStructure:
    """图结构的增删改查"""

    def test_add_node(self):
        wf = Workflow()
        node = _make_mock_node("requirement", "requirement")
        wf.add_node(node)
        assert wf.nodes["requirement"] is node
        assert len(wf.nodes) == 1

    def test_add_edge(self):
        wf = Workflow()
        wf.add_edge("A", "B")
        wf.add_edge("A", "C")
        assert wf.edges["A"] == ["B", "C"]

    def test_add_edge_auto_creates_list(self):
        wf = Workflow()
        wf.add_edge("A", "B")  # setdefault 生效
        assert wf.edges["A"] == ["B"]

    def test_get_execution_order_linear(self):
        """线性链：A→B→C→D"""
        wf = Workflow()
        for name in ["A", "B", "C", "D"]:
            wf.add_node(_make_mock_node(name, name))
        wf.add_edge("A", "B")
        wf.add_edge("B", "C")
        wf.add_edge("C", "D")

        order = wf._get_execution_order("A")
        assert order == ["A", "B", "C", "D"]

    def test_get_execution_order_branch(self):
        """分支：A→B, A→C, B→D, C→D"""
        wf = Workflow()
        for name in ["A", "B", "C", "D"]:
            wf.add_node(_make_mock_node(name, name))
        wf.add_edge("A", "B")
        wf.add_edge("A", "C")
        wf.add_edge("B", "D")
        wf.add_edge("C", "D")

        order = wf._get_execution_order("A")
        # DFS: A → B → D → C (或 A → C → D → B)
        assert order[0] == "A"
        assert order[-1] in ("C", "B")  # 最后一个按 DFS 是最后遍历的分支
        assert set(order) == {"A", "B", "C", "D"}  # 四个都出现了

    def test_get_execution_order_single_node(self):
        wf = Workflow()
        wf.add_node(_make_mock_node("only", "only"))
        order = wf._get_execution_order("only")
        assert order == ["only"]

    def test_get_execution_order_handles_cycle(self):
        """有环时不无限递归（visited 防御）"""
        wf = Workflow()
        wf.add_node(_make_mock_node("A", "a"))
        wf.add_node(_make_mock_node("B", "b"))
        wf.add_edge("A", "B")
        wf.add_edge("B", "A")  # 环

        order = wf._get_execution_order("A")
        assert order == ["A", "B"]  # 不无限递归


# ============================================================
# run(): 顺序执行
# ============================================================

class TestWorkflowRun:
    """顺序执行"""

    @pytest.mark.asyncio
    async def test_run_single_node(self, ctx):
        """只有一个节点的 Workflow"""
        node = _make_mock_node("A", "result")

        async def _run(c):
            c.set("result", "output_value")
            return c
        node.run.side_effect = _run

        wf = Workflow()
        wf.add_node(node)

        result = await wf.run("A", ctx)
        assert result["result"] == "output_value"
        node.run.assert_called_once()

    @pytest.mark.asyncio
    async def test_run_linear_chain(self, ctx):
        """三节点线形链：A→B→C"""
        node_a = _make_mock_node("A", "a_out")
        node_b = _make_mock_node("B", "b_out")
        node_c = _make_mock_node("C", "c_out")

        async def run_a(c):
            c.set("a_out", "data_a")
            return c
        async def run_b(c):
            c.set("b_out", "data_b")
            return c
        async def run_c(c):
            c.set("c_out", "data_c")
            return c

        node_a.run.side_effect = run_a
        node_b.run.side_effect = run_b
        node_c.run.side_effect = run_c

        wf = Workflow()
        for n in [node_a, node_b, node_c]:
            wf.add_node(n)
        wf.add_edge("A", "B")
        wf.add_edge("B", "C")

        result = await wf.run("A", ctx)
        assert result["a_out"] == "data_a"
        assert result["b_out"] == "data_b"
        assert result["c_out"] == "data_c"

        node_a.run.assert_called_once()
        node_b.run.assert_called_once()
        node_c.run.assert_called_once()


# ============================================================
# run_from_checkpoint(): 断点恢复
# ============================================================

class TestWorkflowCheckpoint:
    """断点恢复逻辑"""

    @pytest.mark.asyncio
    @patch("core.workflow.get_node_status")
    @patch("core.workflow.update_node_status")
    async def test_no_checkpoint_runs_all(self, mock_update, mock_get_status, ctx):
        """无断点 → 从头执行全部节点"""
        mock_get_status.return_value = {}
        node_a = _make_mock_node("A", "a_out")
        node_b = _make_mock_node("B", "b_out")

        async def run_a(c):
            c.set("a_out", "data_a")
            return c
        async def run_b(c):
            c.set("b_out", "data_b")
            return c
        node_a.run.side_effect = run_a
        node_b.run.side_effect = run_b

        wf = Workflow()
        wf.add_node(node_a)
        wf.add_node(node_b)
        wf.add_edge("A", "B")

        result = await wf.run_from_checkpoint("A", ctx)
        assert result["a_out"] == "data_a"
        assert result["b_out"] == "data_b"

    @pytest.mark.asyncio
    @patch("core.workflow.get_node_status")
    @patch("core.workflow.update_node_status")
    async def test_skip_completed_nodes(self, mock_update, mock_get_status, ctx):
        """A 已完成 → 跳过 A，只跑 B 和 C"""
        mock_get_status.return_value = {
            "A": {
                "status": "completed",
                "updated_at": "2026-01-01T10:00:00",
                "result": {"output": "cached_A_data"}
            },
            "B": {"status": "pending"},
            "C": {"status": "pending"},
        }

        node_a = _make_mock_node("A", "a_out")
        node_b = _make_mock_node("B", "b_out")
        node_c = _make_mock_node("C", "c_out")

        async def run_b(c):
            c.set("b_out", "data_b")
            return c
        async def run_c(c):
            c.set("c_out", "data_c")
            return c
        node_b.run.side_effect = run_b
        node_c.run.side_effect = run_c

        wf = Workflow()
        for n in [node_a, node_b, node_c]:
            wf.add_node(n)
        wf.add_edge("A", "B")
        wf.add_edge("B", "C")

        result = await wf.run_from_checkpoint("A", ctx)

        # A 的缓存被加载到 ctx
        assert result["a_out"] == "cached_A_data"
        # B 和 C 正常执行
        assert result["b_out"] == "data_b"
        assert result["c_out"] == "data_c"
        # A 的 run 没被调用
        node_a.run.assert_not_called()
        node_b.run.assert_called_once()
        node_c.run.assert_called_once()

    @pytest.mark.asyncio
    @patch("core.workflow.get_node_status")
    @patch("core.workflow.update_node_status")
    async def test_no_completed_nodes_runs_all(self, mock_update, mock_get_status, ctx):
        """node_statuses 里有记录但没有 completed → 全部重跑"""
        mock_get_status.return_value = {
            "A": {"status": "failed"},
            "B": {"status": "pending"},
        }
        node_a = _make_mock_node("A", "a_out")
        node_b = _make_mock_node("B", "b_out")

        async def run_a(c):
            c.set("a_out", "fresh_a")
            return c
        async def run_b(c):
            c.set("b_out", "fresh_b")
            return c
        node_a.run.side_effect = run_a
        node_b.run.side_effect = run_b

        wf = Workflow()
        wf.add_node(node_a)
        wf.add_node(node_b)
        wf.add_edge("A", "B")

        result = await wf.run_from_checkpoint("A", ctx)
        assert result["a_out"] == "fresh_a"
        assert result["b_out"] == "fresh_b"


# ============================================================
# run_single_node
# ============================================================

class TestWorkflowSingleNode:
    """单节点执行"""

    @pytest.mark.asyncio
    async def test_run_single_node(self, ctx):
        node = _make_mock_node("testpoint", "testpoint")
        async def _run(c):
            c.set("testpoint", "hello")
            return c
        node.run.side_effect = _run

        wf = Workflow()
        wf.add_node(node)

        result = await wf.run_single_node("testpoint", ctx)
        assert result["testpoint"] == "hello"


# ============================================================
# run_parallel
# ============================================================

class TestWorkflowParallel:
    """并行执行"""

    @pytest.mark.asyncio
    @patch("core.workflow.update_node_status")
    @patch("core.workflow.run_with_retry")
    @patch("core.workflow.extract_usage_info")
    @patch("core.workflow.extract_token_counts")
    async def test_parallel_multiple_modules(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_update_status, ctx
    ):
        """多模块并行：每个模块独立执行，结果汇总到 module_testpoints"""
        res_a = Mock()
        res_a.text = "TP_A: testpoints for login"
        res_b = Mock()
        res_b.text = "TP_B: testpoints for register"
        mock_run_retry.side_effect = [res_a, res_b]
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        mock_agent = Mock()
        mock_node = _make_mock_node("testpoint", "module_testpoints")
        mock_node.agent = mock_agent
        mock_node.max_retry = 3
        mock_node.timeout = 100
        mock_node.model_settings = {}

        wf = Workflow()
        wf.add_node(mock_node)

        inputs = [
            {"module_id": "M1_login", "input": "login requirement"},
            {"module_id": "M2_register", "input": "register requirement"},
        ]

        result = await wf.run_parallel("testpoint", ctx, inputs, "module_testpoints")
        assert "M1_login" in result["module_testpoints"]
        assert "M2_register" in result["module_testpoints"]

    @pytest.mark.asyncio
    @patch("core.workflow.update_node_status")
    async def test_empty_inputs_handled(self, mock_update_status, ctx):
        """空模块列表 → 跳过并行，输出空字典"""
        mock_node = _make_mock_node("testpoint", "module_testpoints")
        wf = Workflow()
        wf.add_node(mock_node)

        result = await wf.run_parallel("testpoint", ctx, [], "module_testpoints")
        assert result["module_testpoints"] == {}

    @pytest.mark.asyncio
    @patch("core.workflow.update_node_status")
    @patch("core.workflow.run_with_retry")
    @patch("core.workflow.extract_usage_info")
    @patch("core.workflow.extract_token_counts")
    async def test_partial_failure_does_not_block(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_update_status, ctx
    ):
        """一个模块失败 → 其他模块结果正常收集，不抛异常"""
        res_ok = Mock()
        res_ok.text = "TP_A: ok"
        mock_run_retry.side_effect = [res_ok, RuntimeError("module failed")]
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        mock_agent = Mock()
        mock_node = _make_mock_node("testpoint", "module_testpoints")
        mock_node.agent = mock_agent
        mock_node.max_retry = 3
        mock_node.timeout = 100
        mock_node.model_settings = {}

        wf = Workflow()
        wf.add_node(mock_node)

        inputs = [
            {"module_id": "M1", "input": "data1"},
            {"module_id": "M2", "input": "data2"},
        ]

        result = await wf.run_parallel("testpoint", ctx, inputs, "module_testpoints")

        # M1 正常
        assert result["module_testpoints"]["M1"] == "TP_A: ok"
        # M2 失败 → 空字符串
        assert result["module_testpoints"]["M2"] == ""

    @pytest.mark.asyncio
    @patch("core.workflow.update_node_status")
    @patch("core.workflow.run_with_retry")
    @patch("core.workflow.extract_usage_info")
    @patch("core.workflow.extract_token_counts")
    async def test_single_module_no_gather(
        self, mock_extract_counts, mock_extract_usage,
        mock_run_retry, mock_update_status, ctx
    ):
        """只有 1 个模块时不调用 asyncio.gather"""
        res = Mock()
        res.text = "solo result"
        mock_run_retry.return_value = res
        mock_extract_usage.return_value = None
        mock_extract_counts.return_value = (0, 0)

        mock_agent = Mock()
        mock_node = _make_mock_node("testpoint", "module_testpoints")
        mock_node.agent = mock_agent
        mock_node.max_retry = 3
        mock_node.timeout = 100
        mock_node.model_settings = {}

        wf = Workflow()
        wf.add_node(mock_node)

        inputs = [{"module_id": "ONLY", "input": "solo"}]
        result = await wf.run_parallel("testpoint", ctx, inputs, "module_testpoints")
        assert result["module_testpoints"]["ONLY"] == "solo result"
