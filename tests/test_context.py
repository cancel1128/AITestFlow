#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Context 上下文容器 + TokenStats 单元测试（Pytest）

覆盖：
  - Context: 存取删迭代、默认值、contains、len
  - TokenStats: 累加、ensure_node、from_persisted、report
"""
import pytest
import threading

from core.context import Context, TokenStats


# ============================================================
# Context 测试 — 本质就是一个字典包装，验证行为正确
# ============================================================

class TestContext:
    """Context 数据容器"""

    # ---------- 基础存取 ----------

    def test_set_and_get(self):
        ctx = Context()
        ctx.set("name", "login_test")
        assert ctx.get("name") == "login_test"

    def test_get_with_default(self):
        ctx = Context()
        assert ctx.get("missing", "default_val") == "default_val"

    def test_get_missing_no_default_returns_none(self):
        ctx = Context()
        assert ctx.get("missing") is None

    def test_set_returns_self_for_chaining(self):
        ctx = Context()
        result = ctx.set("a", 1).set("b", 2)
        assert result is ctx
        assert ctx.get("a") == 1
        assert ctx.get("b") == 2

    # ---------- 字典协议 ----------

    def test_getitem(self):
        ctx = Context({"key": "value"})
        assert ctx["key"] == "value"

    def test_getitem_missing_raises_keyerror(self):
        ctx = Context()
        with pytest.raises(KeyError):
            _ = ctx["not_exists"]

    def test_setitem(self):
        ctx = Context()
        ctx["key"] = 42
        assert ctx["key"] == 42

    def test_contains(self):
        ctx = Context({"a": 1})
        assert "a" in ctx
        assert "b" not in ctx

    def test_delitem(self):
        ctx = Context({"a": 1})
        del ctx["a"]
        assert "a" not in ctx

    def test_iter(self):
        ctx = Context({"a": 1, "b": 2})
        keys = list(ctx)
        assert keys == ["a", "b"]

    def test_len(self):
        ctx = Context({"a": 1, "b": 2, "c": 3})
        assert len(ctx) == 3

    def test_repr(self):
        ctx = Context({"a": 1})
        r = repr(ctx)
        assert "a" in r
        assert "1" in r

    # ---------- 初始化 ----------

    def test_init_with_dict(self):
        ctx = Context({"task": "login"})
        assert ctx["task"] == "login"

    def test_init_with_none(self):
        ctx = Context()
        assert len(ctx) == 0

    def test_init_default_arg(self):
        ctx = Context(None)
        assert len(ctx) == 0

    def test_init_makes_copy_not_reference(self):
        """修改外部 dict 不影响 Context"""
        d = {"x": 1}
        ctx = Context(d)
        d["x"] = 999
        assert ctx["x"] == 1  # 不受影响

    # ---------- 边界 ----------

    def test_overwrite_key(self):
        ctx = Context({"k": 1})
        ctx.set("k", "new")
        assert ctx.get("k") == "new"

    def test_empty_context_iter(self):
        ctx = Context()
        assert list(ctx) == []
        assert len(ctx) == 0


# ============================================================
# TokenStats 测试
# ============================================================

class TestTokenStats:
    """Token 统计器"""

    def test_add_new_node(self):
        ts = TokenStats()
        ts.add("requirement", {"input_token_count": 100, "output_token_count": 50, "total_token_count": 150})
        usage = ts.get_node_usage("requirement")
        assert usage == {"input": 100, "output": 50, "total": 150}
        assert ts.input_tokens == 100
        assert ts.output_tokens == 50
        assert ts.total_tokens == 150

    def test_add_multiple_times_accumulates(self):
        """同一个节点多次 add 是累加"""
        ts = TokenStats()
        ts.add("requirement", {"input_token_count": 100, "output_token_count": 50})
        ts.add("requirement", {"input_token_count": 200, "output_token_count": 100})
        usage = ts.get_node_usage("requirement")
        assert usage["total"] == 450  # 150 + 300

    def test_add_multiple_nodes(self):
        ts = TokenStats()
        ts.add("node_a", {"input_token_count": 100, "output_token_count": 50, "total_token_count": 150})
        ts.add("node_b", {"input_token_count": 30, "output_token_count": 10, "total_token_count": 40})
        assert ts.total_tokens == 190

    def test_add_with_none_usage(self):
        """usage 为 None 时不应崩溃"""
        ts = TokenStats()
        ts.add("a_node")
        assert ts.total_tokens == 0
        usage = ts.get_node_usage("a_node")
        assert usage == {"input": 0, "output": 0, "total": 0}

    def test_add_with_empty_dict(self):
        ts = TokenStats()
        ts.add("a_node", {})
        usage = ts.get_node_usage("a_node")
        assert usage["total"] == 0

    def test_ensure_node(self):
        """ensure_node 只注册节点不累加"""
        ts = TokenStats()
        ts.ensure_node("gap")
        usage = ts.get_node_usage("gap")
        assert usage == {"input": 0, "output": 0, "total": 0}
        assert ts.total_tokens == 0  # 不影响总计

    def test_ensure_node_idempotent(self):
        """重复 ensure_node 不改变数据"""
        ts = TokenStats()
        ts.ensure_node("x")
        ts.add("x", {"input_token_count": 10, "output_token_count": 5, "total_token_count": 15})
        ts.ensure_node("x")  # 不应把已累加的数据清零
        assert ts.get_node_usage("x")["total"] == 15

    def test_get_node_usage_missing(self):
        ts = TokenStats()
        assert ts.get_node_usage("nope") is None

    def test_report(self):
        ts = TokenStats()
        ts.add("req", {"input_token_count": 100, "output_token_count": 50, "total_token_count": 150})
        ts.add("tp", {"input_token_count": 80, "output_token_count": 20, "total_token_count": 100})

        report = ts.report()
        assert report["workflow"]["input_tokens"] == 180
        assert report["workflow"]["output_tokens"] == 70
        assert report["workflow"]["total_tokens"] == 250
        assert len(report["nodes"]) == 2

    # ---------- from_persisted ----------

    def test_from_persisted(self):
        """从数据库恢复的 node_statuses 重建 TokenStats"""
        node_statuses = {
            "requirement": {
                "token_usage": {"input": 100, "output": 50, "total": 150}
            },
            "testpoint": {
                "token_usage": {"input": 80, "output": 20, "total": 100}
            },
            "aggregator": {
                "token_usage": None
            },
        }
        ts = TokenStats.from_persisted(node_statuses)
        assert ts.total_tokens == 250
        assert ts.get_node_usage("requirement")["total"] == 150
        # aggregator 无 token_usage 但有 ensure_node 注册
        assert ts.get_node_usage("aggregator") is not None
        assert ts.get_node_usage("aggregator")["total"] == 0

    def test_from_persisted_empty(self):
        ts = TokenStats.from_persisted({})
        assert ts.total_tokens == 0
        assert ts.report()["nodes"] == []

    # ---------- 线程安全（非严格验证，但确认不崩溃） ----------

    def test_concurrent_add_does_not_crash(self):
        """多线程并发 add 不抛异常、数据不丢失"""
        ts = TokenStats()
        errors = []

        def add_one():
            try:
                for _ in range(100):
                    ts.add("n", {"input_token_count": 1, "output_token_count": 0, "total_token_count": 1})
            except Exception as e:
                errors.append(e)

        threads = [threading.Thread(target=add_one) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors
        assert ts.total_tokens == 1000  # 10 线程 × 100 次
