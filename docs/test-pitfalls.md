# 测试踩坑全记录

> 给 AITestCraft 写 171 个 Pytest 用例过程中踩过的坑，按类型归类。
> 面试时可选取 2-3 个典型坑来讲，证明"真正写过测试"。

---

## 一、Python 环境问题

### 1. uv 绕过 conda 环境

**现象**：`uv sync` 在 `d:\AITestHelper` 下创建了 `.venv`，用的是 Python 3.14 而非 conda 的 Python 3.11。

**原因**：uv 默认在当前目录创建独立虚拟环境，不会自动检测 conda env。

**解决**：用 conda env 内的 uv 路径执行：
```bash
/d/py/Anaconda3/envs/aitestcraft/Scripts/uv.exe run pytest tests/ -v
```

**教训**：conda + uv 混用时，确保 uv 本身安装在 conda 环境里。

### 2. ModuleNotFoundError

**现象**：`ModuleNotFoundError: No module named 'agents.base'`

**原因**：pytest 默认不在项目根目录找包，`tests/` 目录下的文件 import 不到 `agents/`、`core/` 等。

**解决**：两种方式：
- `PYTHONPATH=d:/AITestHelper pytest tests/`
- `pyproject.toml` 配置 `[tool.pytest.ini_options]` 加路径

---

## 二、async 测试问题

### 3. pytest-asyncio 未配置

**现象**：
```
async def functions are not natively supported.
You need to install a suitable plugin for your async framework
```

**原因**：装了 `pytest-asyncio==1.4.0`，但没有开启 auto 模式。老版本不加 `@pytest.mark.asyncio` 装饰器就不认。

**解决**：在 `pyproject.toml` 加：
```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
```

之后所有 `async def test_xxx()` 自动识别，不需要手动加装饰器。

---

## 三、Mock 路径错误（最高频，踩了 4 次以上）

### 核心规则

> **patch 要 patch 目标对象所在的模块，不是定义它的模块。**

### 案例 1：`check_doc_support`

```python
# ❌ 错误
@patch("api.services.content_resolver.check_doc_support")
# → content_resolver.py 里是 from utils.parsers import check_doc_support
# → check_doc_support 被挂到了 content_resolver 的命名空间
# → 但运行时 utils.parsers.check_doc_support 才是真实存在的位置
# → patch 挂到了错误的名字上，运行时找不到
# → AttributeError: does not have the attribute 'check_doc_support'

# ✅ 正确
@patch("utils.parsers.check_doc_support")
```

### 案例 2：`KityMinderFormatter`

```python
# ❌ 错误
@patch("api.services.task_service.KityMinderFormatter")
# → task_service.py 里是 from formatters import KityMinderFormatter
# → 但运行时它不是 task_service 的属性
# → AttributeError

# ✅ 正确（实际做法）：不 patch KityMinderFormatter，因为它在函数内部 import，
#    直接 mock _parse_result_data 让用例为空 → 跳过格式化逻辑
```

### 案例 3：`parse_doc_url`

```python
# ❌ 错误
@patch("api.services.content_resolver.parse_doc_url")

# ✅ 正确
@patch("utils.parsers.parse_doc_url", new_callable=AsyncMock)
```

---

## 四、Mock 参数顺序错误（踩了 3 次）

### 核心规则

> `@patch` 装饰器从下往上执行，参数从函数签名第一个位置依次接收。

```python
# ❌ 错误：参数顺序跟装饰器顺序一致
@patch("core.node.run_with_retry")       # → 装饰器 1
@patch("core.node.insert_log")           # → 装饰器 2
@patch("core.node.update_node_status")   # → 装饰器 3
async def test_xxx(
    self, mock_run_retry,   # ← 收到了装饰器 3 的 mock！！
    mock_insert_log,         # ← 收到了装饰器 2 的 mock
    mock_update_status       # ← 收到了装饰器 1 的 mock
):
    ...

# ✅ 正确：参数顺序与装饰器顺序相反
@patch("core.node.run_with_retry")
@patch("core.node.insert_log")
@patch("core.node.update_node_status")
async def test_xxx(self, mock_update_status, mock_insert_log, mock_run_retry):
    ...
```

**报错特征**：`TypeError: takes X positional arguments but Y were given`。排查方法：打印 `mock.call_args_list` 看实际收到了什么参数。

---

## 五、测试假设与代码实际行为不符（踩了 5 次）

| 测试场景 | 我的假设 | 代码实际行为 | 修正方式 |
|----------|---------|------------|---------|
| `test_only_one_retry` | `retries=1` 失败后不 sleep | 失败后**先 `sleep(2^0)=1s`，再检查是否最后一次** | 改为断言 `sleep` 被调用了 1 次 |
| `test_parse_markdown_table` | `_parse_result_data()` 能解析裸 Markdown 表格 | 先 `json.loads()`，Markdown 不是合法 JSON → 直接返回空 | 改为验证"非 JSON 字符串返回空" |
| `test_no_filename` | 无文件名默认当 txt 处理 | 无扩展名 → `""` 不在 `ALLOWED_FILE_TYPES` 里 → 400 拒绝 | 改为验证 400 而非通过 |
| `update_task` 调用方式 | `update_task(id, "success")` 位置参数 | 实际签名是 `update_task(id, status="success")` 关键字参数 | `c.args[1]` 改为 `c.kwargs["status"]` |
| `test_json_basic_flow` Token 序列化 | `token_stats` 纯 Mock 就行 | 代码里 `json.dumps(get_node_usage())` 尝试序列化 MagicMock | 额外配 `get_node_usage.return_value = {...}` |

**教训**：写测试前必须通读源码，不能靠"合理的假设"。Mock 测试验证的是**代码的真实行为**，而不是你的预期行为。

---

## 六、Pydantic Response Model 校验

**现象**：
```
ResponseValidationError:
  {'type': 'missing', 'loc': ('response', 'result', 'json'), 'msg': 'Field required'}
```

**原因**：`GET /result/{task_id}` 的 `response_model=ResultResponse` 声明了返回数据必须有 `result.json` 和 `result.xmind` 字段。Mock 的 `build_result` 返回了不完整的 dict → FastAPI 在返回前做 Pydantic 校验 → 500。

**解决**：Mock `build_result` 返回无结果状态（`result: None, message: "任务无结果"`），绕过校验。或者不 Mock `build_result`，Mock `get_task` 返回 `status=running` → endpoint 直接返回"执行中"。

---

## 七、全局状态污染

**现象**：`test_second_call_returns_cached_client` 单独跑通过，跟其他测试一起跑时随机失败。

**原因**：`_client_cache` 是模块级全局变量。前一个测试在缓存里放了东西，后一个测试的 Mock 没法控制缓存状态。

**解决**：
```python
@pytest.fixture(autouse=True)
def clear_cache():
    _client_cache.clear()
    yield
    _client_cache.clear()
```

`autouse=True` 保证每个测试前后缓存都是干净的。类似问题在 `TokenStats`（数据库状态）中也可能出现，同样用 fixture 隔离。

---

## 八、源码 Bug 发现

**发现过程**：写 `test_node.py` 的 JSON 节点异常路径测试时，三个异常测试（空输出 / 解析失败 / Schema 校验失败）需要额外 mock `extract_token_counts`——正常流程下不需要。回看源码确认：

```
Node.run() 执行顺序：
  77  result = await run_with_retry(agent, payload)    ← AI 调用
  104 usage_info = extract_usage_info(result)            ← 提取 Token
  116 ctx["token_stats"].add(self.name, {...})           ← Token 已累加！
  ...
  149 parsed = safe_loads(raw_str)                       ← JSON 解析（可能抛异常）
  161 parsed = validate_schema(parsed, self.schema)      ← Schema 校验（可能抛异常）
```

如果 JSON 解析/Schema 校验失败，Token 已经计入统计，但节点标记 `failed`。任务重试后 Token 翻倍。

详见 [docs/bug-token-counting-before-validation.md](docs/bug-token-counting-before-validation.md)。

---

## 统计

| 踩坑类型 | 次数 | 最典型 |
|----------|------|--------|
| Mock 路径错误 | 4+ | `check_doc_support` 路径 |
| Mock 参数顺序 | 3 | `@patch` 栈顺序反转 |
| 测试假设错误 | 5 | retry 逻辑 / update_task 签名 |
| async 配置 | 1 | `asyncio_mode = "auto"` |
| Pydantic 校验 | 1 | `response_model` |
| 全局状态污染 | 1 | `_client_cache` |
| Python 环境 | 2 | uv/conda 混用 |
| **源码 Bug** | 1 | Token 统计时序 |

## 面试话术

> "写 171 个测试用例的过程中，Mock 路径和参数顺序是最频繁的技术问题——核心规则是 patch 要 patch 使用时的路径、参数顺序要跟装饰器栈反向。测试假设与代码实际行为也出现了几次冲突，每次修正都是更深入理解源码的过程。最大收获是发现了一个 Token 统计时序 bug：代码在 JSON 校验之前就累加了 Token，异常路径下统计数据会翻倍。这个 bug 在生产环境几乎不可能发现——token 报告看起来数字正常，只有单元测试走异常路径才能暴露。"
