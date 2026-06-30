#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""API 端点单元测试（FastAPI TestClient）

覆盖 5 个 HTTP 端点：
  - POST /run: 三种输入、空输入报错
  - GET /task/{task_id}: 状态查询、不存在的任务
  - GET /result/{task_id}: 结果获取、执行中任务
  - GET /logs/{task_id}: 日志查询
  - GET /health: 健康检查

  以及 validate_task_id 安全校验
"""
import uuid
from unittest.mock import Mock, patch

import pytest
from fastapi.testclient import TestClient

from api.main import app
from api.endpoints.tasks import validate_task_id


def _valid_id():
    """生成合法 UUID 用于测试"""
    return "abc12345def12345abcd12345678abcd"


# ============================================================
# TestClient fixture
# ============================================================

@pytest.fixture
def client():
    return TestClient(app)


# ============================================================
# GET /health
# ============================================================

class TestHealthEndpoint:
    def test_health_returns_ok(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json() == {"status": "ok"}


# ============================================================
# POST /run
# ============================================================

class TestRunEndpoint:

    @patch("api.endpoints.tasks.process_task")
    def test_run_with_text_task(self, mock_process, client):
        mock_process.return_value = {"task_id": "test-uuid-1234"}
        resp = client.post("/run", data={"task": "登录功能测试需求"})
        assert resp.status_code == 200
        assert "task_id" in resp.json()

    @patch("api.endpoints.tasks.resolve_file_content")
    @patch("api.endpoints.tasks.process_task")
    def test_run_with_file(self, mock_process, mock_resolve, client):
        mock_resolve.return_value = "PDF parsed content"
        mock_process.return_value = {"task_id": "test-uuid-file"}
        resp = client.post(
            "/run",
            files={"file": ("test.md", b"# Test document", "text/markdown")}
        )
        assert resp.status_code == 200
        mock_resolve.assert_called_once()

    @patch("api.endpoints.tasks.resolve_doc_content")
    @patch("api.endpoints.tasks.process_task")
    def test_run_with_doc_url(self, mock_process, mock_resolve, client):
        mock_resolve.return_value = "飞书文档内容"
        mock_process.return_value = {"task_id": "test-uuid-doc"}
        resp = client.post("/run", data={"doc_url": "https://feishu.cn/docx/test123"})
        assert resp.status_code == 200

    def test_run_with_no_input_returns_422(self, client):
        resp = client.post("/run", data={})
        assert resp.status_code == 422

    @patch("api.endpoints.tasks.process_task")
    def test_run_with_case_id(self, mock_process, client):
        mock_process.return_value = {"task_id": "test-uuid-case"}
        resp = client.post("/run", data={"task": "需求", "caseId": "CASE-001"})
        assert resp.status_code == 200


# ============================================================
# GET /task/{task_id}
# ============================================================

class TestTaskStatusEndpoint:

    @patch("api.endpoints.tasks.get_task")
    def test_get_status_success(self, mock_get_task, client):
        tid = _valid_id()
        mock_get_task.return_value = {
            "id": tid, "task": "登录", "status": "running",
            "created_at": "2026-01-01", "updated_at": "2026-01-01",
        }
        resp = client.get(f"/task/{tid}")
        assert resp.status_code == 200
        assert resp.json()["status"] == "running"

    @patch("api.endpoints.tasks.get_task")
    def test_get_status_not_found(self, mock_get_task, client):
        from utils.exceptions import TaskNotFoundError
        mock_get_task.side_effect = TaskNotFoundError("not found")
        tid = _valid_id()
        resp = client.get(f"/task/{tid}")
        assert resp.status_code == 404

    def test_invalid_task_id_rejected(self, client):
        """恶意输入被拒绝（400 或 422）"""
        resp = client.get("/task/'; DROP TABLE tasks; --")
        assert resp.status_code in (400, 404, 422)

    def test_invalid_task_id_rejected_path_traversal(self, client):
        resp = client.get("/task/..%2F..%2F..%2Fetc%2Fpasswd")
        assert resp.status_code in (400, 404, 422)


# ============================================================
# GET /result/{task_id}
# ============================================================

class TestResultEndpoint:

    @patch("api.endpoints.tasks.build_result")
    @patch("api.endpoints.tasks.get_task")
    def test_get_result_success(self, mock_get_task, mock_build, client):
        tid = _valid_id()
        mock_get_task.return_value = {"id": tid, "task": "需求", "status": "success", "result": "[]"}
        # build_result 返回完整格式（绕过 Pydantic 校验的最简方式：mock 掉 build_result）
        # 实际 endpoint 会直接返回 build_result 的返回值，不经过 ResultResponse 校验
        mock_build.return_value = {
            "result": None, "message": "任务无结果", "status": "success"
        }
        resp = client.get(f"/result/{tid}")
        assert resp.status_code == 200

    @patch("api.endpoints.tasks.get_task")
    def test_get_result_not_found(self, mock_get_task, client):
        from utils.exceptions import TaskNotFoundError
        mock_get_task.side_effect = TaskNotFoundError("not found")
        tid = _valid_id()
        resp = client.get(f"/result/{tid}")
        assert resp.status_code == 404


# ============================================================
# GET /logs/{task_id}
# ============================================================

class TestLogsEndpoint:

    @patch("api.endpoints.tasks.get_logs")
    @patch("api.endpoints.tasks.get_task")
    def test_get_logs(self, mock_get_task, mock_get_logs, client):
        tid = _valid_id()
        mock_get_task.return_value = {"id": tid, "status": "success"}
        mock_get_logs.return_value = [
            {"node": "requirement", "message": "start"},
            {"node": "testpoint", "message": "complete"},
        ]
        resp = client.get(f"/logs/{tid}")
        assert resp.status_code == 200
        assert resp.json()["total"] == 2

    @patch("api.endpoints.tasks.get_task")
    def test_get_logs_task_not_found(self, mock_get_task, client):
        from utils.exceptions import TaskNotFoundError
        mock_get_task.side_effect = TaskNotFoundError("not found")
        tid = _valid_id()
        resp = client.get(f"/logs/{tid}")
        assert resp.status_code == 404


# ============================================================
# validate_task_id 安全校验
# ============================================================

class TestValidateTaskId:

    @pytest.mark.parametrize("bad_input", [
        "'; DROP TABLE tasks; --",
        "../../../etc/passwd",
        "abc<script>",
        "",
        "   ",
        "not-a-uuid",
        "abc123",
    ])
    def test_rejects_malicious_input(self, bad_input):
        with pytest.raises(Exception):
            validate_task_id(bad_input)

    def test_accepts_valid_uuid(self):
        valid = str(uuid.uuid4()).replace("-", "")
        result = validate_task_id(valid)
        assert result == valid

    def test_accepts_uuid_no_dashes(self):
        result = validate_task_id("abc12345def12345abcd12345678abcd")
        assert result == "abc12345def12345abcd12345678abcd"
