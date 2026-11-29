# 补丁 E · 多轮改写（让「那家电呢」变成一条能跑的 SQL）

## 问题定位

`03_全流程说明.md:75` 写着「携带上下文轮数 3 —— 支持『那家电呢』这类追问」。
但三条工作流的开始节点只有 `file` + `question`（`:96` `:144` `:203`），**没有任何历史输入**。

所以真实链路是：

```
用户：10月为什么跌了        → anomaly_diag，正常
用户：那家电呢             → question = "那家电呢"
                            → 生成 SQL 的模型看到：「那家电呢」+ schema
                            → 既不知道查什么指标，也不知道哪个月
                            → 大概率生成 SELECT ... WHERE 品类='家电'（全周期）
                            → 解读层把它写成「10 月家电销售额 10,977.46 元」
                            ← 数字是真的，但期间是错的，而且没人会发现
```

这是「看起来能跑、结果是错的」那一类 bug，比报错危险得多。

## 修法：入口加一个改写节点

```
开始(question, history) → 改写 → 工作流(standalone_question)
```

### 大模型节点「问题改写」

- 输入：`question`、`history`（最近 2 轮问答）、`schema_text`
- 输出：JSON
- 随机性 0.1

**系统提示词**

```
你是对话改写器。把用户的当前问题改写成一条「不依赖上下文也能被理解」的完整问题。
只改写，不回答，不计算，不给数字。

输出 JSON，且只输出 JSON：
{
  "standalone_question": "改写后的完整问题",
  "inherited": ["从上下文继承的信息，逐条列出"],
  "missing": ["仍然缺失、无法从上下文补出的信息"],
  "need_clarify": true/false,
  "clarify_question": "缺失信息必须追问时的一句话"
}

【继承规则】
1. 当前问题省略了主语/指标/时间时，从上文继承最近一次出现的那一项
   - 「那家电呢」→ 继承指标（销售额）与时间（上期问的月份），只替换维度为家电
2. 继承来的信息必须写进 inherited，便于排查；不许悄悄补
3. 上文没有的信息不许猜。比如上文只问过「10 月为什么跌了」，
   用户问「那 8 月呢」，8 月有明确月份 → 不要改写，也不要追问
4. 当前问题已经是完整问题时，standalone_question 原样返回，inherited 置空

【need_clarify 规则】
只有在「继承后仍然缺关键信息」时才置 true：
- 缺时间 → "你想看哪个月？"
- 缺指标 → "你想看销售额、订单数还是别的指标？"
- 指代不明（「那个品类」但上文有多个品类）→ 列出候选让用户选

【禁止】
- 不许把「为什么跌了」改写成「销售额是多少」（改变了意图）
- 不许在改写结果里出现任何数字结论（如「下降 47%」）
- 不许补上文没提过的维度或指标
```

**用户提示词**

```
【最近两轮对话】
{{history}}

【当前问题】
{{question}}

【文件字段】
{{schema_text}}
```

### 代码节点「改写结果校验」

```python
import json, re

async def main(args: Args) -> Output:
    p = args.params
    raw = str(p.get("rewrite_json") or "")
    original = p.get("question") or ""
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        obj = json.loads(m.group()) if m else {}
    except Exception:
        obj = {}

    sq = (obj.get("standalone_question") or "").strip()
    # 改写失败就退回原问题，绝不阻断主链路
    if not sq:
        sq = original
    # 改写结果里出现数字结论（带 % 或 元）→ 视为污染，退回原问题
    if re.search(r"\d+(?:\.\d+)?\s*(%|元|单)", sq) and not re.search(r"\d{4}-\d{2}", sq):
        sq = original

    return {
        "standalone_question": sq,
        "inherited": "；".join(obj.get("inherited") or []),
        "missing": "；".join(obj.get("missing") or []),
        "need_clarify": bool(obj.get("need_clarify")),
        "clarify_question": obj.get("clarify_question") or "",
    }
```

> 改写节点的 `standalone_question` 才是后续所有 SQL 生成的输入；原始 `question` 只用于展示和日志。

---

## 必须补的测试用例（现在一条都没有）

| # | 上两轮 | 当前问题 | 期望 standalone_question | 期望 need_clarify |
|---|---|---|---|---|
| 1 | 上传文件 / 「10 月为什么跌了」 | 那家电呢 | 10 月家电为什么跌了 | false |
| 2 | 同上 | 换渠道看看 | 10 月各渠道销售额对比 | false |
| 3 | 同上 | 上个月呢 | 9 月为什么跌了 | false |
| 4 | 上传文件 / 「10 月销售额多少」 | 那 9 月呢 | 9 月销售额是多少 | false |
| 5 | 上传文件 / 「10 月销售额多少」 | 再按品类拆一下 | 10 月各品类销售额 | false |
| 6 | 上传文件 / 「出了一份 10 月月报」 | 加上退款率 | 出一份 10 月经营月报，包含退款率 | false |
| 7 | 无 | 那家电呢 | — | **true**（无上下文可继承） |
| 8 | 「10 月销售额多少」 | 那个品类卖得最好 | — | **true**（指代不明，需列候选） |

第 7、8 条是关键：**改写节点最重要的能力不是补全，是知道什么时候补不出来**。
没有这两条，改写会把「那家电呢」硬改成一个看似合理但错误的问题 —— 从「答错」变成「自信地答错」。

---

## 接进扣子的顺序

1. 工作流 `开始` 增加 `chat_history`（String，由智能体把最近 2 轮拼成文本传入）与 `schema_text`（可选）；扣子若无法直接传历史，把改写做成**独立的第 4 条工作流**，由智能体先调它，再调业务工作流。
2. 改写节点的输出接到生成 SQL 节点的 `question` 入参。
3. 三条工作流都要改（`file_query` / `anomaly_diag` / `report_gen`），否则「那家电呢」在归因里仍然是裸的五个字。
4. 跑完第 8 张表里的 8 条用例，把结果记进评测集（`eval/run_eval.py` 里加 `M` 组）。
