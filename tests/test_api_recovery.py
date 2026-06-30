#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""API Recovery 任务恢复测试

覆盖：
  - recover_interrupted_tasks: 无任务/有任务/限制数量/恢复失败
  - _create_tracked_task: 后台任务管理
"""
from unittest.mock import AsyncMock, Mock, call, patch

import pytest

from api.recovery import recover_interrupted_tasks, _create_tracked_task


# ============================================================
# recover_interrupted_tasks 测试
# ============================================================

class TestRecoverInterruptedTasks:
    """任务恢复"""

    @patch("api.recovery.get_tasks_by_status")
    async def test_no_tasks_to_recover(self, mock_get_tasks):
        """没有待恢复的任务 → 返回 0"""
        mock_get_tasks.return_value = []

        count = await recover_interrupted_tasks()
        assert count == 0

    @patch("api.recovery.Config")
    @patch("api.recovery._create_tracked_task")
    @patch("api.recovery.get_last_completed_node")
    @patch("api.recovery.update_task")
    @patch("api.recovery.get_tasks_by_status")
    async def test_recovers_running_tasks(
        self, mock_get_tasks, mock_update,
        mock_last_node, mock_tracked, mock_config
    ):
        """running 状态的任务被恢复"""
        mock_config.TASK_RECOVERY_INTERVAL = 0.01
        mock_config.TASK_RECOVERY_MAX_COUNT = 10
        mock_get_tasks.return_value = [
            {"id": "task-1", "task": "需求1", "status": "running",
             "created_at": "2026-01-01T10:00:00", "updated_at": "10:00"},
            {"id": "task-2", "task": "需求2", "status": "running",
             "created_at": "2026-01-01T09:00:00", "updated_at": "09:00"},
        ]
        mock_last_node.return_value = "requirement"

        count = await recover_interrupted_tasks()

        assert count == 2
        assert mock_tracked.call_count == 2
        # 每个任务应该被更新为 running
        assert mock_update.call_count == 2

    @patch("api.recovery.Config")
    @patch("api.recovery._create_tracked_task")
    @patch("api.recovery.get_last_completed_node")
    @patch("api.recovery.update_task")
    @patch("api.recovery.get_tasks_by_status")
    async def test_respects_max_recover_limit(
        self, mock_get_tasks, mock_update,
        mock_last_node, mock_tracked, mock_config
    ):
        """超过 max_recover 时只恢复前 N 个"""
        mock_config.TASK_RECOVERY_INTERVAL = 0.001
        mock_config.TASK_RECOVERY_MAX_COUNT = 2
        mock_get_tasks.return_value = [
            {"id": f"task-{i}", "task": f"需求{i}", "status": "running",
             "created_at": f"2026-01-01T0{i}:00:00"} for i in range(5)
        ]
        mock_last_node.return_value = None

        count = await recover_interrupted_tasks(max_recover=2)

        assert count == 2
        assert mock_tracked.call_count == 2  # 只恢复了 2 个

    @patch("api.recovery.Config")
    @patch("api.recovery._create_tracked_task")
    @patch("api.recovery.get_last_completed_node")
    @patch("api.recovery.update_task")
    @patch("api.recovery.get_tasks_by_status")
    async def test_one_recovery_fails_others_continue(
        self, mock_get_tasks, mock_update,
        mock_last_node, mock_tracked, mock_config
    ):
        """某个任务恢复失败 → 不影响其他任务"""
        mock_config.TASK_RECOVERY_INTERVAL = 0.001
        mock_config.TASK_RECOVERY_MAX_COUNT = 10
        mock_get_tasks.return_value = [
            {"id": "task-1", "task": "需求1", "status": "running",
             "created_at": "2026-01-01T10:00:00"},
            {"id": "task-2", "task": "需求2", "status": "running",
             "created_at": "2026-01-01T09:00:00"},
        ]
        mock_last_node.side_effect = [
            "requirement",        # task-1 正常
            RuntimeError("boom"), # task-2 恢复失败
        ]

        count = await recover_interrupted_tasks()

        # task-1 成功 + task-2 失败 = 1 个成功恢复
        assert count == 1

    @patch("api.recovery.get_tasks_by_status")
    async def test_recover_pending_tasks(self, mock_get_tasks):
        """pending 状态的任务也纳入恢复"""
        mock_get_tasks.return_value = [
            {"id": "task-1", "task": "需求", "status": "pending",
             "created_at": "2026-01-01", "updated_at": "10:00"}
        ]

        with patch("api.recovery._create_tracked_task"), \
             patch("api.recovery.update_task"), \
             patch("api.recovery.get_last_completed_node", return_value=None), \
             patch("api.recovery.Config") as mock_cfg:
            mock_cfg.TASK_RECOVERY_INTERVAL = 0.001
            mock_cfg.TASK_RECOVERY_MAX_COUNT = 10
            count = await recover_interrupted_tasks()
            assert count == 1


# ============================================================
# _create_tracked_task 测试（轻量）
# ============================================================

class TestCreateTrackedTask:
    """后台任务跟踪"""

    @pytest.mark.asyncio
    async def test_tracked_task(self):
        """创建并跟踪异步任务"""
        async def dummy():
            return "ok"

        task = _create_tracked_task(dummy())
        # 等待完成
        result = await task
        assert result == "ok"
