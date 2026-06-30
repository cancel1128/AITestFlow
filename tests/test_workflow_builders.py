#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Workflow Builders 管线装配层单元测试

覆盖：
  - 7 个 input_fn：动态构造节点输入
  - _gap_condition：覆盖率/风险条件判断
  - _parse_modules：需求 Markdown 表格 → 模块列表
  - _build_module_testpoint_inputs：模块拆分逻辑
  - build_workflow：完整 7 节点管线装配
"""
import pytest
from unittest.mock import Mock, patch

from core.context import Context
from core.workflow_builders import (
    _build_requirement_input,
    _build_testpoint_input,
    _build_aggregator_input,
    _build_testcase_input,
    _build_review_coverage_input,
    _build_gap_input,
    _gap_condition,
    _parse_modules,
    _build_module_testpoint_inputs,
    _extract_risk_level,
    _to_text,
    build_workflow,
)


# ============================================================
# input_fn 测试：每个节点怎么从 ctx 取数据
# ============================================================

class TestInputFunctions:
    """各节点 input_fn"""

    def test_requirement_input(self):
        ctx = Context({"task": "登录功能需求"})
        assert _build_requirement_input(ctx) == "登录功能需求"

    def test_testpoint_input_has_requirement(self):
        ctx = Context({"requirement": "# 需求分析\n..."})
        assert _build_testpoint_input(ctx) == "# 需求分析\n..."

    def test_testpoint_input_no_requirement(self):
        ctx = Context({})
        assert _build_testpoint_input(ctx) == ""

    def test_aggregator_input_string(self):
        """module_testpoints 是字符串：直接返回"""
        ctx = Context({"module_testpoints": "all testpoints"})
        assert _build_aggregator_input(ctx) == "all testpoints"

    def test_aggregator_input_dict(self):
        """module_testpoints 是 dict：拼接各模块"""
        ctx = Context({"module_testpoints": {
            "M1": "login testpoints",
            "M2": "register testpoints",
        }})
        result = _build_aggregator_input(ctx)
        assert "### M1" in result
        assert "login testpoints" in result
        assert "### M2" in result
        assert "register testpoints" in result

    def test_aggregator_fallback_to_testpoint(self):
        """module_testpoints 不存在：fallback 到 testpoint"""
        ctx = Context({"testpoint": "| TP001 | 登录测试 |"})
        result = _build_aggregator_input(ctx)
        assert "TP001" in result

    def test_testcase_input_from_grouped(self):
        ctx = Context({"grouped_testpoints": "# 聚合测试点"})
        assert _build_testcase_input(ctx) == "# 聚合测试点"

    def test_testcase_input_fallback_to_testpoint(self):
        ctx = Context({"testpoint": "| TP001 |"})
        assert _build_testcase_input(ctx) == "| TP001 |"

    def test_review_coverage_input(self):
        """review/coverage 节点需要三个上游输出"""
        ctx = Context({
            "requirement": "# 需求",
            "grouped_testpoints": "## 测试点",
            "testcase": "## 测试用例",
        })
        result = _build_review_coverage_input(ctx)
        assert "## 需求信息" in result
        assert "## 测试点" in result
        assert "## 测试用例" in result

    def test_gap_input(self):
        ctx = Context({
            "testcase": [{"id": "TC001"}],
            "review": "# 评审结果\n问题列表\n- 缺少边界用例",
            "coverage": "# 覆盖率\n风险等级: high",
        })
        result = _build_gap_input(ctx)
        assert "测试用例" in result
        assert "评审结果" in result
        assert "覆盖率分析" in result


# ============================================================
# _gap_condition 测试
# ============================================================

class TestGapCondition:
    """gap 节点触发条件"""

    @pytest.mark.parametrize("coverage_text,expected", [
        ("风险等级: high", True),
        ("风险等级: medium", True),
        ("风险等级: low", False),
        ("无风险等级字段", False),
    ])
    def test_risk_based_trigger(self, coverage_text, expected):
        ctx = Context({
            "review": "",
            "coverage": coverage_text,
        })
        assert _gap_condition(ctx) == expected

    def test_has_issues_triggers(self):
        """有问题列表 → 触发"""
        ctx = Context({
            "review": "问题列表\n- 缺少边界值测试\n- 异常覆盖不足",
            "coverage": "风险等级: low",
        })
        assert _gap_condition(ctx) is True

    def test_no_issues_or_risk_skips(self):
        """没问题列表 + 风险低 → 跳过"""
        ctx = Context({
            "review": "审查通过，质量良好",
            "coverage": "风险等级: low\n覆盖率: 95%",
        })
        assert _gap_condition(ctx) is False

    def test_has_missing_triggers(self):
        """有未覆盖场景 → 触发"""
        ctx = Context({
            "review": "",
            "coverage": "风险等级: low\n未覆盖场景\n- 并发登录\n- Session管理",
        })
        assert _gap_condition(ctx) is True


# ============================================================
# _parse_modules 测试
# ============================================================

class TestParseModules:
    """需求 Markdown 表格 → 模块列表"""

    def test_single_module(self):
        text = "| M1 | 登录模块 | P0 | 用户名密码登录，密码>=6位 |"
        modules = _parse_modules(text)
        assert len(modules) == 1
        assert modules[0]["id"] == "M1"
        assert modules[0]["name"] == "登录模块"
        assert modules[0]["priority"] == "P0"

    def test_multiple_modules(self):
        text = """| M1 | 登录 | P0 | 用户名密码 |
| M2 | 注册 | P1 | 手机号注册 |"""
        modules = _parse_modules(text)
        assert len(modules) == 2
        assert modules[0]["id"] == "M1"
        assert modules[1]["id"] == "M2"

    def test_no_modules_in_text(self):
        modules = _parse_modules("这是普通文本，没有表格")
        assert modules == []

    def test_with_detail_sections(self):
        text = """| M1 | 登录模块 | P0 | 登录功能描述 |

## M1: 登录模块

### 角色
- 普通用户

### 规则
- 密码不少于6位"""
        modules = _parse_modules(text)
        assert len(modules) == 1
        assert "普通用户" in modules[0].get("detail", "")


# ============================================================
# _build_module_testpoint_inputs 测试
# ============================================================

class TestBuildModuleInputs:
    """模块拆分逻辑"""

    @patch("core.workflow_builders.Config")
    def test_few_modules_use_all(self, mock_config):
        """模块数 <= 阈值（默认3）→ 不拆分，ALL 模式"""
        mock_config.MODULE_SPLIT_THRESHOLD = 3
        ctx = Context({"requirement": "| M1 | 登录 | P0 | desc |"})

        inputs = _build_module_testpoint_inputs(ctx)
        assert len(inputs) == 1
        assert inputs[0]["module_id"] == "ALL"

    @patch("core.workflow_builders.Config")
    def test_many_modules_split(self, mock_config):
        """模块数 > 阈值 → 按模块拆分"""
        mock_config.MODULE_SPLIT_THRESHOLD = 1
        ctx = Context({"requirement": """| M1 | 登录 | P0 | d1 |
| M2 | 注册 | P1 | d2 |
| M3 | 找回密码 | P1 | d3 |"""})

        inputs = _build_module_testpoint_inputs(ctx)
        assert len(inputs) == 3
        assert inputs[0]["module_id"] == "M1"
        assert inputs[1]["module_id"] == "M2"


# ============================================================
# _to_text 工具函数
# ============================================================

class TestToText:
    def test_string_passthrough(self):
        assert _to_text("hello") == "hello"

    def test_none_returns_default(self):
        assert _to_text(None) == ""
        assert _to_text(None, "fallback") == "fallback"

    def test_dict_to_json(self):
        result = _to_text({"a": 1, "b": "测试"})
        assert "a" in result
        assert "测试" in result


# ============================================================
# _extract_risk_level 测试
# ============================================================

class TestExtractRiskLevel:
    def test_high(self):
        assert _extract_risk_level("风险等级: high") == "high"
        assert _extract_risk_level("风险等级：HIGH 需要关注") == "high"

    def test_medium(self):
        assert _extract_risk_level("风险等级: medium") == "medium"

    def test_low_default(self):
        assert _extract_risk_level("风险等级: low") == "low"
        assert _extract_risk_level("没有风险信息") == "low"


# ============================================================
# build_workflow 集成
# ============================================================

class TestBuildWorkflow:
    """完整 7 节点管线装配"""

    def test_builds_seven_nodes(self):
        """build_workflow 产出 7 个节点 + 6 条边"""
        agents = {
            "requirement": Mock(),
            "testpoint": Mock(),
            "aggregator": Mock(),
            "testcase": Mock(),
            "review": Mock(),
            "coverage": Mock(),
            "gap": Mock(),
        }
        wf = build_workflow(agents)

        assert len(wf.nodes) == 7
        assert len(wf.edges) == 6
        # 验证边连接
        assert wf.edges["requirement"] == ["testpoint"]
        assert wf.edges["testpoint"] == ["aggregator"]
        assert wf.edges["aggregator"] == ["testcase"]
        assert wf.edges["testcase"] == ["review"]
        assert wf.edges["review"] == ["coverage"]
        assert wf.edges["coverage"] == ["gap"]

    def test_builds_linear_execution_order(self):
        agents = {k: Mock() for k in
            ["requirement", "testpoint", "aggregator", "testcase", "review", "coverage", "gap"]}
        wf = build_workflow(agents)

        order = wf._get_execution_order("requirement")
        assert order == ["requirement", "testpoint", "aggregator", "testcase",
                         "review", "coverage", "gap"]

    def test_model_configs_applied_to_review_and_coverage(self):
        """model_configs 只为 review/coverage 设置了特殊参数"""
        agents = {k: Mock() for k in
            ["requirement", "testpoint", "aggregator", "testcase", "review", "coverage", "gap"]}
        model_configs = {
            "review": {"model_id": "gpt-4o", "settings": {"temperature": 0.1}},
            "coverage": {"model_id": "gpt-4o-mini", "settings": {"temperature": 0.2}},
        }
        wf = build_workflow(agents, model_configs)

        # review 节点应用了 model_settings
        review_node = wf.nodes["review"]
        assert review_node.model_settings == {"temperature": 0.1}

        # requirement 没用 model_configs，用的是 Config 默认值
        req_node = wf.nodes["requirement"]
        assert "temperature" in req_node.model_settings  # Config.MODEL_SETTINGS 默认

