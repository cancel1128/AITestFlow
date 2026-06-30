# Bug #1: JSON 节点 Token 统计在输出校验前写入

---

## 怎么发现的

给 `Node.run()` 写单元测试时，需要 mock `extract_usage_info` 和 `extract_token_counts` 来验证 Token 统计是否正确。我按 "AI 返回 → JSON 解析失败 → 抛异常"的路径写测试用例，发现**不需要配 Token mock 就能走到 `safe_loads()`**，感觉不对劲——回看源码，确认了问题。

---

## 问题代码

[core/node.py:104-157](core/node.py) 的 `run()` 方法：

```python
# ===== 第 104 行：提取 Token（这是成功调用的真实消耗）=====
usage_info = extract_usage_info(result)
if usage_info:
    input_tokens, output_tokens = extract_token_counts(usage_info)
    ctx["token_stats"].add(self.name, {          # ← Token 已累加！
        "input_token_count": input_tokens,
        "output_token_count": output_tokens,
        "total_token_count": input_tokens + output_tokens
    })

# ... 中间是 Markdown 分支（直接 return，不受影响）...

# ===== 第 148 行：JSON 解析 =====
try:
    parsed = safe_loads(raw_str)          # ← 这里可能抛异常
except Exception as e:
    update_node_status(task_id, self.name, "failed", ...)
    raise NodeExecutionError(...)

# ===== 第 159 行：Schema 校验 =====
if self.schema:
    try:
        parsed = validate_schema(parsed, self.schema)  # ← 这里也可能抛
    except SchemaValidationError as e:
        update_node_status(task_id, self.name, "failed", ...)
        raise
```

**Token 累加在第 116 行，JSON 校验在第 148-167 行。** 后者失败时，前者已经写了。

---

## 为什么会出问题

**场景**：gap 节点（唯一用 `output_format="json"` 的节点）AI 返回了格式错误的内容。

```
第 1 次：AI 返回 → Token +200（写入了 ctx）→ safe_loads 失败 → 抛异常 → 节点标记 failed
         ↓ task_service 检测到失败，调用 run_from_checkpoint 重试
第 2 次：AI 重新调用 → Token +210 → safe_loads 成功 → 节点标记 completed
         ↓
    最终 TokenStats.report() 显示 gap 节点消耗 410 token
    实际有效消耗：210 token（第 1 次的 200 是浪费的）
```

注意：失败的那次 `update_node_status("failed", ...)` 没有传 `token_usage=` 参数（第 156 行），所以 **DB 持久化不受影响**——但**内存中的 `ctx["token_stats"]` 已经污染了**。

如果任务在 Workflow 层重试（`task_service.py` 最多重试 3 次），且每次都是 JSON 解析失败，最终 `TokenStats` 报告会多算 2-3 倍的 Token。

---

## 严重程度

| 维度 | 评估 |
|------|------|
| 影响范围 | 仅 `output_format="json"` 的节点（当前只有 gap） |
| 触发条件 | AI 返回格式错误的 JSON，且触发了 Workflow 层重试 |
| DB 数据 | **不受影响**（失败时没写 token_usage） |
| API 返回的统计 | **受影响**（内存 TokenStats 被污染） |
| Markdown 节点 | **不受影响**（空输出用默认值，不抛异常） |

---

## 修复方案

**把 Token 累加移到校验之后**——只有确认输出合法才计数。

```python
async def run(self, ctx: Context) -> Context:
    # ... AI 调用 ...

    raw_str = str(raw).strip()
    usage_info = extract_usage_info(result)

    # 先做格式校验（根据 output_format）
    if self.output_format == "md":
        if not raw_str:
            raw_str = "# 分析结果\n\n未生成分析内容"
        ctx.set(self.output_key, raw_str)
    else:
        # JSON 节点
        if not raw_str:
            raise NodeExecutionError("JSON输出为空")
        parsed = safe_loads(raw_str)           # ← 先校验
        if self.schema:
            parsed = validate_schema(parsed, self.schema)  # ← 先校验
        ctx.set(self.output_key, parsed)

    # ← 校验全部通过后，再累加 Token
    if usage_info:
        input_tokens, output_tokens = extract_token_counts(usage_info)
        if input_tokens > 0 or output_tokens > 0:
            token_usage_data = {...}
            ctx["token_stats"].add(self.name, {
                "input_token_count": input_tokens,
                "output_token_count": output_tokens,
                "total_token_count": input_tokens + output_tokens
            })

    # 最后统一写成功状态
    update_node_status(task_id, self.name, "completed", ...)
    return ctx
```

核心思路：**把 Token 累加从"AI 响应后立即执行"改为"输出校验通过后再执行"。**

---

## 面试怎么讲

> "写单元测试的时候发现了一个 Token 统计的时序 bug：代码在 JSON 解析之前就累加了 Token。如果 AI 返回了格式错误的 JSON，Token 已经计入统计了，但节点标记为失败。任务重试成功后，失败那次的 Token 会污染统计报告。我给修复方案是——把 Token 累加移到 safe_loads 和 validate_schema 之后，只有校验通过的输出才计费。这种 bug 在生产环境很难发现，因为 Token 报告看起来正常（只是数字偏高），只有写单元测试走异常路径才能暴露。"

---

## 关联文件

- [core/node.py:104-178](core/node.py) — 问题代码
- [tests/test_node.py](tests/test_node.py) — 发现问题的测试用例
