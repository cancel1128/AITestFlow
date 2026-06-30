# AITestFlow

基于 AI Agent 工作流的智能测试用例自动生成系统。输入自然语言需求或 PDF/飞书/TAPD 文档，经 7 节点 DAG 流水线自动生成结构化测试用例，输出 JSON / Markdown / XMind / KityMinder 多格式文档。

---

## 项目结构

```
AITestFlow/
├── agents/                 # Agent 工厂
│   ├── base.py             # OpenAIChatClient 单例 + SkillsProvider 绑定
│   └── prompts.py          # 通用 Prompt 模板
├── api/                    # API 层
│   ├── endpoints/
│   │   └── tasks.py        # 5 个 REST 端点（/run, /task, /result, /logs, /health）
│   ├── services/
│   │   ├── task_service.py       # 任务生命周期管理 + 断点恢复
│   │   ├── result_service.py     # 结果组装
│   │   └── content_resolver.py   # 多源内容解析入口
│   ├── schemas.py          # Pydantic 数据模型
│   ├── recovery.py         # 启动时任务恢复
│   └── main.py             # FastAPI 应用工厂
├── config/
│   └── config.py           # 单例 Config 类（环境变量驱动 + safe_repr 脱敏）
├── core/                   # 工作流引擎
│   ├── workflow.py         # DAG 编排 + 断点恢复 + 并行执行
│   ├── node.py             # 节点执行器（LLM 调用 → Parser → JSON Schema 校验）
│   ├── context.py          # 上下文容器 + Token 统计持久化
│   ├── workflow_builders.py # 7 节点管线编排 + 各节点 input_fn 定义
│   ├── taskexecution.py    # 任务执行入口
│   ├── retry.py            # 指数退避重试（2^i 秒）
│   └── schemas.py          # JSON Schema（用例 / gap 填充）
├── skills/                 # Prompt as Code（8 个 Skill）
│   ├── requirement-parser/       # 需求解析
│   ├── testpoint-extractor/      # 测试点提取
│   ├── module-aggregator/        # 多模块测试点聚合
│   ├── testpoint-deduplicator/   # 测试点去重
│   ├── testcase-generator/       # 测试用例生成
│   ├── testcase-reviewer/        # 用例质量审查
│   ├── testcase-coverage/        # 覆盖率分析
│   └── gap-filler/               # 风险缺口填充
├── tests/                  # Pytest 自动化测试（14 文件 196 用例）
│   ├── test_workflow.py          # 工作流引擎核心逻辑
│   ├── test_workflow_builders.py # 管线编排
│   ├── test_node.py              # 节点执行器
│   ├── test_context.py           # 上下文容器
│   ├── test_retry.py             # 重试策略
│   ├── test_agents.py            # Agent 工厂
│   ├── test_storage.py           # SQLite 数据访问层
│   ├── test_utils.py             # 工具函数
│   ├── test_formatters.py        # 多格式输出器
│   ├── test_api_endpoints.py     # API 端点集成测试
│   ├── test_api_task_service.py  # 任务服务
│   ├── test_api_result_service.py # 结果服务
│   ├── test_api_content_resolver.py # 内容解析
│   └── test_api_recovery.py      # 任务恢复
├── storage/
│   ├── db.py               # SQLite 连接池 + Schema 初始化
│   └── repositories.py     # 数据访问层（tasks / logs / node_status）
├── utils/
│   ├── parsers/            # 文档平台解析器（插件式注册）
│   │   ├── feishu.py       # 飞书（文档/知识库/多维表格）
│   │   ├── yuque.py        # 语雀
│   │   ├── tapd.py         # TAPD
│   │   ├── shimo.py        # 石墨
│   │   └── confluence.py   # Confluence
│   ├── pdf_parser.py       # PDF 解析（文本 + OCR 双通道）
│   ├── md_parser.py        # Markdown 结构化解析
│   ├── json_utils.py       # JSON 容错解析
│   ├── token_utils.py      # Token 计数工具
│   ├── logger.py           # 日志配置
│   └── exceptions.py       # 自定义异常
├── formatters/             # 输出格式器
│   ├── markdown_formatter.py
│   ├── xmind_formatter.py
│   └── kityminder_formatter.py
├── main.py                 # 启动入口
├── run_task.py             # 命令行运行脚本
├── pyproject.toml          # 依赖管理（UV）
└── docs/                   # 技术文档
```

---

## 核心功能

| 功能 | 说明 |
|------|------|
| **7 节点 DAG 流水线** | 需求解析 → 测试点提取 → 模块聚合 → 用例生成 → 质量审查 → 覆盖率分析 → 缺口填充 |
| **多源需求输入** | 纯文本 / PDF 上传 / 飞书 / 语雀 / TAPD / 石墨 / Confluence 链接 |
| **断点恢复** | 节点失败后自动跳过已完成节点，重试不重复消耗 Token |
| **Token 用量统计** | 按任务、按节点记录 input/output Token，数据持久化到 SQLite |
| **多格式输出** | JSON / Markdown / XMind 8 / XMind 2023 / KityMinder |
| **PDF 智能解析** | 文本提取 + 多模态 OCR 双通道，处理扫描件和图片 |
| **Prompt as Code** | 8 个 SKILL.md 独立管理 Prompt，定义角色 + 输入输出格式 + 示例 |
| **自动化测试** | 196 个 Pytest 用例覆盖工作流引擎、API、存储、格式化全链路 |

---

## 技术栈

| 分类 | 技术 |
|------|------|
| 语言 | Python 3.11+ |
| Web 框架 | FastAPI + uvicorn |
| AI 框架 | agent_framework（微软开源） |
| LLM | DeepSeek Chat API（OpenAI 兼容协议） |
| 数据库 | SQLite（原生 sqlite3） |
| 测试框架 | Pytest + pytest-asyncio |
| PDF 解析 | PyMuPDF |
| 依赖管理 | UV |

---

## 快速开始

### 1. 安装依赖

```bash
uv sync
```

### 2. 配置环境变量

编辑 `.env`：

```ini
# LLM 配置（必填）
OPENAI_API_KEY=your_api_key
OPENAI_CHAT_MODEL_ID=deepseek-chat
OPENAI_BASE_URL=https://api.deepseek.com/v1

# 服务器
SERVER_HOST=127.0.0.1
SERVER_PORT=8001
```

### 3. 启动服务

```bash
python main.py
```

访问 `http://127.0.0.1:8001/docs` 查看 Swagger API 文档。

### 4. 运行测试

```bash
# 全量测试（196 用例）
pytest tests/ -v

# 仅工作流引擎测试
pytest tests/test_workflow.py tests/test_workflow_builders.py -v

# 仅 API 集成测试
pytest tests/test_api_endpoints.py -v
```

---

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | `/run` | 提交任务（文本/PDF/文档链接） |
| GET | `/task/{task_id}` | 查询任务状态 |
| GET | `/result/{task_id}` | 获取生成结果 |
| GET | `/logs/{task_id}` | 获取节点级执行日志 |
| GET | `/health` | 健康检查 |

### 提交任务示例

```bash
# 纯文本
curl -X POST http://127.0.0.1:8001/run \
  -F "task=用户登录功能的需求文档..."

# 上传 PDF
curl -X POST http://127.0.0.1:8001/run \
  -F "file=@requirements.pdf"

# 飞书文档链接
curl -X POST http://127.0.0.1:8001/run \
  -F "doc_url=https://feishu.cn/docx/xxxxx"
```

---

## 工作流

```
需求解析 ──→ 测试点提取 ──→ 模块聚合 ──→ 用例生成 ──→ 质量审查 ──→ 覆盖率分析 ──→ 缺口填充
   │            │            │            │            │            │            │
 Markdown    Markdown     Markdown     Markdown     Markdown     Markdown      JSON
                                                                           (Schema 校验)
```

| 节点 | Skill | 输入 | 输出格式 | 说明 |
|------|-------|------|----------|------|
| requirement | requirement-parser | 原始需求 | Markdown | 拆解模块/角色/规则/边界 |
| testpoint | testpoint-extractor | 结构化需求 | Markdown | 提取测试点（类型+优先级） |
| aggregator | module-aggregator | 多模块测试点 | Markdown | 按模块合并分组（纯代码） |
| testcase | testcase-generator | 分组测试点 | Markdown | 生成可执行用例（步骤+断言+数据） |
| review | testcase-reviewer | 用例+需求 | Markdown | 质量评分/问题列表/优化建议 |
| coverage | testcase-coverage | 用例+需求 | Markdown | 覆盖率百分比/风险等级/未覆盖场景 |
| gap | gap-filler | 全量上下文 | JSON | 条件触发：风险高或覆盖率低时补缺失用例 |

> **设计决策**：前 6 个节点输出 Markdown（LLM 输出 Markdown 比 JSON 更稳定），只有最终结果节点 gap 使用 JSON Schema 严格校验。

---

## 测试体系

| 层级 | 覆盖内容 | 文件数 | 用例数 |
|------|---------|--------|--------|
| 单元测试 | workflow / node / context / retry / agents / storage / utils / formatters | 9 | 135 |
| 集成测试 | API 端点 / task_service / result_service / content_resolver / recovery | 5 | 61 |
| **合计** | | **14** | **196** |

### 测试策略

- **Mock LLM 响应**：解除对 DeepSeek API 的网络依赖，全量测试本地离线运行
- **pytest-asyncio**：覆盖 `asyncio.gather` 并行执行路径
- **参数化**：边界值、异常路径、多模块场景全部参数化覆盖

---

## 文档平台支持

| 平台 | 配置项 | 资源类型 |
|------|--------|----------|
| 飞书 | `FEISHU_USER_ACCESS_TOKEN` | 文档 / 知识库 / 多维表格 |
| 语雀 | `YUQUE_API_TOKEN` | 知识库文档 |
| TAPD | `TAPD_API_USER` + `TAPD_API_PASSWORD` | 需求 / 缺陷 |
| 石墨 | `SHIMO_CLIENT_ID` + `SHIMO_CLIENT_SECRET` + `SHIMO_API_TOKEN` | 文档 |
| Confluence | `CONFLUENCE_BASE_URL` + `CONFLUENCE_EMAIL` + `CONFLUENCE_API_TOKEN` | Wiki 页面 |

---

## 配置说明

| 环境变量 | 说明 | 默认值 |
|---------|------|--------|
| `OPENAI_API_KEY` | LLM API Key | - |
| `OPENAI_CHAT_MODEL_ID` | 默认模型 | `deepseek-chat` |
| `OPENAI_BASE_URL` | API 地址 | `https://api.deepseek.com/v1` |
| `SERVER_HOST` | 监听地址 | `127.0.0.1` |
| `SERVER_PORT` | 监听端口 | `8001` |
| `LOG_LEVEL` | 日志级别 | `INFO` |
| `AGENT_TIMEOUT_SECONDS` | 节点超时（秒） | `1000` |
| `PDF_VISION_MODEL_ID` | OCR 模型 | `deepseek-v4-flash` |
| `PDF_MAX_PAGES` | PDF 最大页数 | `50` |

---

## 许可证

MIT License
