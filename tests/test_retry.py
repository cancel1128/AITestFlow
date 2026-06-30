#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Retry 重试模块单元测试（Pytest + pytest-asyncio）

覆盖：
  - 首次成功不重试
  - 失败重试直到成功
  - 全部失败后抛出最后一次异常
  - retries=0 抛 ValueError
  - 指数退避间隔验证
"""
import asyncio
from unittest.mock import AsyncMock, Mock, patch

import pytest

from core.retry import run_with_retry


@pytest.fixture
def mock_agent():
    """创建一个 mock agent，默认一次成功"""
    agent = Mock()
    agent.run = AsyncMock()
    return agent


# ============================================================
# 正常流程
# ============================================================

@pytest.mark.asyncio
async def test_first_attempt_succeeds(mock_agent):
    """首次调用成功，直接返回，不重试"""
    fake_result = Mock()
    mock_agent.run.return_value = fake_result

    result = await run_with_retry(mock_agent, "hello", retries=3)

    assert result is fake_result
    assert mock_agent.run.call_count == 1


@pytest.mark.asyncio
async def test_retry_after_failure_then_succeeds(mock_agent):
    """失败 2 次后第 3 次成功"""
    mock_agent.run.side_effect = [
        ValueError("fail 1"),
        TimeoutError("fail 2"),
        Mock(name="success"),
    ]

    result = await run_with_retry(mock_agent, "hello", retries=3)

    assert result is not None
    assert mock_agent.run.call_count == 3


# ============================================================
# 全部失败
# ============================================================

@pytest.mark.asyncio
async def test_all_attempts_fail_raises_last_error(mock_agent):
    """全部重试失败，抛出最后一次的异常"""
    last_err = RuntimeError("final failure")
    mock_agent.run.side_effect = [
        ValueError("fail 1"),
        TimeoutError("fail 2"),
        last_err,
    ]

    with pytest.raises(RuntimeError, match="final failure"):
        await run_with_retry(mock_agent, "hello", retries=3)

    assert mock_agent.run.call_count == 3


# ============================================================
# 参数校验
# ============================================================

@pytest.mark.asyncio
async def test_retries_must_be_positive(mock_agent):
    """retries <= 0 时抛 ValueError"""
    with pytest.raises(ValueError, match="retries 必须大于 0"):
        await run_with_retry(mock_agent, "hello", retries=0)

    with pytest.raises(ValueError, match="retries 必须大于 0"):
        await run_with_retry(mock_agent, "hello", retries=-1)


# ============================================================
# 指数退避间隔
# ============================================================

@pytest.mark.asyncio
async def test_exponential_backoff_timing(mock_agent):
    """验证重试间隔：1s → 2s → 4s"""
    mock_agent.run.side_effect = [
        ValueError(),
        ValueError(),
        Mock(name="success"),
    ]

    with patch("core.retry.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        await run_with_retry(mock_agent, "hello", retries=3)

    # 调用 2 次 sleep（第 1 次失败后等 1s，第 2 次失败后等 2s）
    assert mock_sleep.call_count == 2
    assert mock_sleep.call_args_list[0].args == (1,)   # 2^0
    assert mock_sleep.call_args_list[1].args == (2,)   # 2^1


# ============================================================
# 超时
# ============================================================

@pytest.mark.asyncio
async def test_timeout_handling(mock_agent):
    """asyncio.TimeoutError 被正确捕获并重试"""
    mock_agent.run.side_effect = [
        asyncio.TimeoutError(),
        Mock(name="success"),
    ]

    with patch("core.retry.asyncio.sleep", new_callable=AsyncMock):
        result = await run_with_retry(mock_agent, "hello", retries=3, timeout=5)

    assert result is not None
    assert mock_agent.run.call_count == 2


@pytest.mark.asyncio
async def test_default_values_from_config(mock_agent):
    """不传 retries 和 timeout 时使用 Config 默认值"""
    mock_agent.run.return_value = Mock()

    result = await run_with_retry(mock_agent, "hello")

    assert result is not None
    assert mock_agent.run.call_count == 1
    # Config.RETRY_MAX_RETRIES = 3, Config.AGENT_TIMEOUT_SECONDS = 1000
    # 验证被正常调用了（不抛异常即可）


# ============================================================
# 边界
# ============================================================

@pytest.mark.asyncio
async def test_empty_payload(mock_agent):
    """空 payload 正常传递"""
    mock_agent.run.return_value = Mock()
    result = await run_with_retry(mock_agent, "", retries=2)
    assert result is not None


@pytest.mark.asyncio
async def test_only_one_retry(mock_agent):
    """retries=1：只尝试 1 次，失败后 sleep(1s) 再抛异常"""
    mock_agent.run.side_effect = ValueError("boom")

    with patch("core.retry.asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
        with pytest.raises(ValueError, match="boom"):
            await run_with_retry(mock_agent, "hello", retries=1)

    # retries=1：失败后仍会 sleep(2^0)=1s，然后检测到是最后一次重试，抛异常
    mock_sleep.assert_called_once_with(1)
