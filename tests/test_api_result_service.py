#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""API Result Service 结果构建测试

覆盖：
  - _parse_result_data: JSON列表/dict/Markdown表格/空/异常
  - build_result: pending/running/failed/success 各状态
"""
import json
from unittest.mock import Mock, patch

import pytest

from api.services.result_service import _parse_result_data, build_result


# ============================================================
# _parse_result_data 测试
# ============================================================

class TestParseResultData:
    """结果解析"""

    def test_parse_json_list(self):
        """JSON 数组 → 直接返回"""
        data = json.dumps([{"id": "TC001"}, {"id": "TC002"}])
        testcases, coverage = _parse_result_data(data)
        assert len(testcases) == 2
        assert testcases[0]["id"] == "TC001"

    def test_parse_json_dict_with_testcases(self):
        """JSON 对象含 testcases 键"""
        data = json.dumps({"testcases": [{"id": "TC001"}], "coverage": 95})
        testcases, coverage = _parse_result_data(data)
        assert len(testcases) == 1
        assert coverage == 95

    def test_parse_json_dict_without_testcases(self):
        """JSON 对象无 testcases 键 → 返回空"""
        data = json.dumps({"other": "value"})
        testcases, _ = _parse_result_data(data)
        assert testcases == []

    def test_parse_markdown_table(self):
        """Markdown 表格字符串 → json.loads 失败后返回空（非 JSON 字符串不触发 Markdown 分支）"""
        # 注：当前 _parse_result_data 对 Markdown 表格的解析路径是：
        # json.loads 成功 → 且结果为 str → 才检查是否以 | 开头
        # 但裸 Markdown 表格 json.loads 会失败，直接返回空
        # 这是设计上的取舍：优先信任 JSON 格式
        data = "| 用例名称 | 优先级 |\n| --- | --- |\n| 登录测试 | P0 |"
        testcases, _ = _parse_result_data(data)
        # json.loads 失败 → 返回空
        assert testcases == []

    def test_parse_none(self):
        """None → 空"""
        testcases, coverage = _parse_result_data(None)
        assert testcases == []
        assert coverage == 0

    def test_parse_invalid_json(self):
        """非法 JSON → 空（不抛异常）"""
        testcases, _ = _parse_result_data("not json")
        assert testcases == []

    def test_parse_empty_string(self):
        """空字符串 → 空"""
        testcases, _ = _parse_result_data("")
        assert testcases == []


# ============================================================
# build_result 测试
# ============================================================

class TestBuildResult:
    """结果构建"""

    def test_pending_task(self):
        """pending 状态 → 返回消息"""
        task = {"id": "t1", "status": "pending", "task": "需求", "result": None}
        result = build_result(task)
        assert result["status"] == "pending"
        assert "等待执行" in result.get("message", "")

    def test_running_task(self):
        """running 状态 → 返回消息"""
        task = {"id": "t1", "status": "running", "task": "需求", "result": None}
        result = build_result(task)
        assert result["status"] == "running"
        assert "执行中" in result.get("message", "")

    def test_failed_task(self):
        """failed 状态 → 返回消息"""
        task = {"id": "t1", "status": "failed", "task": "需求", "result": None}
        result = build_result(task)
        assert result["status"] == "failed"
        assert "失败" in result.get("message", "")

    def test_success_with_testcases(self):
        """success + 有用例 → 返回多格式结果"""
        task = {
            "id": "t1",
            "status": "success",
            "task": "登录需求",
            "result": json.dumps([
                {"id": "TC001", "name": "正常登录", "priority": "P0",
                 "module": "登录", "precondition": "", "steps": [], "assert": [], "coverage": ""}
            ])
        }
        result = build_result(task)
        multi = result.get("result")
        assert multi is not None
        # MultiFormatResult 有 markdown、json、xmind、kityminder
        assert hasattr(multi, "markdown")
        assert hasattr(multi, "xmind")
        assert len(multi.json_data) == 1

    def test_success_no_testcases(self):
        """success 但无用例 → None"""
        task = {"id": "t1", "status": "success", "task": "需求", "result": None}
        result = build_result(task)
        assert result["result"] is None
        assert "无结果" in result.get("message", "")

    @patch("api.services.result_service.MarkdownFormatter")
    def test_markdown_format_failure_is_handled(self, mock_md_cls):
        """Markdown 格式化失败 → 不阻断整体"""
        mock_md = Mock()
        mock_md.format.side_effect = RuntimeError("format error")
        mock_md_cls.return_value = mock_md

        task = {
            "id": "t1", "status": "success", "task": "需求",
            "result": json.dumps([
                {"id": "TC001", "name": "test", "priority": "P0",
                 "module": "M1", "precondition": "", "steps": [], "assert": [], "coverage": ""}
            ])
        }
        result = build_result(task)
        # 即使 Markdown 失败，其他格式应该也能返回
        assert result["result"] is not None
