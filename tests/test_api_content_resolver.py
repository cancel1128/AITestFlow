#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""API Content Resolver 文件/文档内容解析测试"""
from unittest.mock import AsyncMock, Mock, patch

import pytest
from fastapi import HTTPException

from api.services.content_resolver import resolve_file_content, resolve_doc_content


class TestResolveFileContent:

    @patch("api.services.content_resolver._parse_markdown")
    async def test_md_file(self, mock_parse):
        mock_parse.return_value = "parsed markdown"
        mock_file = Mock()
        mock_file.filename = "test.md"
        mock_file.read = AsyncMock(side_effect=[b"# Header\nContent", b""])
        result = await resolve_file_content(mock_file)
        assert result == "parsed markdown"

    @patch("api.services.content_resolver._parse_text")
    async def test_txt_file(self, mock_parse):
        mock_parse.return_value = "text content"
        mock_file = Mock()
        mock_file.filename = "readme.txt"
        mock_file.read = AsyncMock(side_effect=[b"hello world", b""])
        result = await resolve_file_content(mock_file)
        assert result == "text content"

    @patch("api.services.content_resolver._parse_pdf", new_callable=AsyncMock)
    async def test_pdf_file(self, mock_parse):
        mock_parse.return_value = "PDF content"
        mock_file = Mock()
        mock_file.filename = "doc.pdf"
        mock_file.read = AsyncMock(side_effect=[b"%PDF-1.4 data", b""])
        result = await resolve_file_content(mock_file)
        assert result == "PDF content"

    async def test_unsupported_file_type(self):
        mock_file = Mock()
        mock_file.filename = "image.png"
        mock_file.read = AsyncMock(side_effect=[b"data", b""])
        with pytest.raises(HTTPException) as exc_info:
            await resolve_file_content(mock_file)
        assert exc_info.value.status_code == 400

    async def test_no_filename_defaults_to_empty_ext(self):
        mock_file = Mock()
        mock_file.filename = None
        mock_file.read = AsyncMock(side_effect=[b"plain text", b""])
        with pytest.raises(HTTPException) as exc_info:
            await resolve_file_content(mock_file)
        assert exc_info.value.status_code == 400

    @patch("api.services.content_resolver.Config")
    async def test_file_too_large(self, mock_config):
        mock_config.MAX_FILE_SIZE = 5
        mock_config.ALLOWED_FILE_TYPES = ["txt"]
        mock_file = Mock()
        mock_file.filename = "test.txt"
        mock_file.read = AsyncMock(side_effect=[b"this is more than 5 bytes", b""])
        with pytest.raises(HTTPException) as exc_info:
            await resolve_file_content(mock_file)
        assert exc_info.value.status_code == 413

    @patch("api.services.content_resolver._parse_markdown")
    async def test_markdown_decode_error(self, mock_parse):
        mock_parse.side_effect = HTTPException(
            status_code=400, detail="文件编码错误"
        )
        mock_file = Mock()
        mock_file.filename = "test.md"
        mock_file.read = AsyncMock(side_effect=[b"\xff\xfe", b""])
        with pytest.raises(HTTPException) as exc_info:
            await resolve_file_content(mock_file)
        assert exc_info.value.status_code == 400


class TestResolveDocContent:
    """文档链接解析（注：check_doc_support/parse_doc_url 是函数内 import from utils.parsers）"""

    @pytest.mark.asyncio
    @patch("utils.parsers.parse_doc_url", new_callable=AsyncMock)
    @patch("utils.parsers.check_doc_support")
    async def test_feishu_doc(self, mock_check, mock_parse):
        mock_parse.return_value = "飞书文档内容"
        result = await resolve_doc_content("https://feishu.cn/docx/test123")
        assert result == "飞书文档内容"
        mock_check.assert_called_once()

    @pytest.mark.asyncio
    @patch("utils.parsers.check_doc_support")
    async def test_unsupported_doc_url(self, mock_check):
        mock_check.side_effect = ValueError("不支持的文档链接")
        with pytest.raises(HTTPException) as exc_info:
            await resolve_doc_content("https://unknown-site.com/doc")
        assert exc_info.value.status_code == 400

    @pytest.mark.asyncio
    @patch("utils.parsers.check_doc_support")
    async def test_permission_error(self, mock_check):
        mock_check.side_effect = PermissionError("token expired")
        with pytest.raises(HTTPException) as exc_info:
            await resolve_doc_content("https://feishu.cn/docx/private")
        assert exc_info.value.status_code == 401
