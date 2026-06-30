#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""API Task Service 任务生命周期测试"""
from unittest.mock import Mock, patch

import pytest

from api.services.task_service import process_task, _execute_task_with_retry


class TestProcessTask:

    @patch("api.services.task_service._create_tracked_task")
    @patch("api.services.task_service.create_task")
    async def test_creates_task_and_returns_task_id(self, mock_create, mock_tracked):
        mock_request = Mock()
        mock_request.app = Mock()
        result = await process_task(mock_request, "登录功能需求")
        assert "task_id" in result
        mock_create.assert_called_once()
        mock_tracked.assert_called_once()

    @patch("api.services.task_service._create_tracked_task")
    @patch("api.services.task_service.create_task")
    async def test_case_id_passed_through(self, mock_create, mock_tracked):
        mock_request = Mock()
        mock_request.app = Mock()
        result = await process_task(mock_request, "需求", case_id="CASE-001")
        assert "task_id" in result


class TestExecuteTaskWithRetry:

    @patch("api.services.task_service.update_task")
    @patch("api.services.task_service.insert_log")
    @patch("api.services.task_service.taskexecution")
    async def test_first_attempt_succeeds(
        self, mock_exec, mock_log, mock_update
    ):
        """首次执行成功：更新为 success"""
        mock_exec.return_value = {"testcases": []}
        await _execute_task_with_retry("task-1", "需求")
        # update_task 使用 keyword args：update_task(task_id, status="success", result=...)
        statuses = [
            c.kwargs.get("status") for c in mock_update.call_args_list
        ]
        assert "success" in statuses

    @patch("api.services.task_service.Config")
    @patch("api.services.task_service.get_last_completed_node")
    @patch("api.services.task_service.update_task")
    @patch("api.services.task_service.insert_log")
    @patch("api.services.task_service.taskexecution")
    async def test_retry_after_failure(
        self, mock_exec, mock_log, mock_update, mock_last_node, mock_config
    ):
        """失败一次后第二次成功 + 断点恢复模式"""
        mock_config.NODE_MAX_RETRY = 3
        mock_last_node.return_value = "requirement"
        mock_exec.side_effect = [
            ValueError("first fail"),
            {"testcases": ["ok"]},
        ]
        await _execute_task_with_retry("task-1", "需求")
        assert mock_exec.call_count == 2
        # 第二次应该用 from_checkpoint=True
        assert mock_exec.call_args_list[1].kwargs["from_checkpoint"] is True

    @patch("api.services.task_service.Config")
    @patch("api.services.task_service.get_last_completed_node")
    @patch("api.services.task_service.update_task")
    @patch("api.services.task_service.insert_log")
    @patch("api.services.task_service.taskexecution")
    async def test_max_retries_exhausted(
        self, mock_exec, mock_log, mock_update, mock_last_node, mock_config
    ):
        """所有重试失败 → 标记 failed"""
        mock_config.NODE_MAX_RETRY = 1
        mock_last_node.return_value = None
        mock_exec.side_effect = RuntimeError("always fail")
        await _execute_task_with_retry("task-1", "需求")
        statuses = [
            c.kwargs.get("status") for c in mock_update.call_args_list
        ]
        assert "failed" in statuses

    @patch("api.services.task_service.update_task")
    @patch("api.services.task_service.insert_log")
    @patch("api.services.task_service.taskexecution")
    async def test_with_case_id_empty_testcases(
        self, mock_exec, mock_log, mock_update
    ):
        """传了 caseId 但用例为空 → 不调用 saveAiResult（不抛异常即可）"""
        mock_exec.return_value = '{"testcases": []}'
        await _execute_task_with_retry("task-1", "需求", case_id="CASE-001")
