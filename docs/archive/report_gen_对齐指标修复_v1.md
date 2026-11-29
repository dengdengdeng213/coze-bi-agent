# report_gen 修复：增加「对齐指标」代码节点

> 问题（2026-11-24 21:10 试运行）：数据层全对，但**解读层把本期/上期读串了**——
> report 写「订单数 17 单（环比 +70.0%）」，实际本期 10 单、上期 17 单，环比应为 **-41.2%**。
> 连带结论也错成「订单数大幅增长，客单价下滑」。
>
> 根因：`columns` 是 12 个逗号分隔的列名、`rows_json` 是 12 个值的嵌套数组，**两串都是字符串**，
> 让大模型在脑内做 12 组 zip 对齐，必然会串。这次串了订单数，下次可能串销售额。
>
> 修法：中间加一个纯字符处理的代码节点，把「列名 + 值」拼成一行一指标的对齐文本，
> 模型只负责排版，不再负责对齐和算百分比。

---

## 一、新增代码节点「对齐指标」

插在 `执行SQL` 和 `报表解读` 之间：

```
开始 → 解析文件 → 生成报表SQL → 安全校验 → 执行SQL → 【对齐指标】→ 报表解读 → 结束
```

### 输入

| 变量名 | 类型 | 值 |
|---|---|---|
| `columns` | String | `执行SQL / columns` |
| `rows_json` | String | `执行SQL / rows_json` |

### 输出

| 变量名 | 类型 |
|---|---|
| `metric_text` | String |

### 代码（Python，全选覆盖）

```python
import json


def to_num(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "").replace("，", "")
    if s == "":
        return None
    try:
        return float(s)
    except Exception:
        return None


def money(n):
    return "{:,.2f}".format(n)


RATE_KEYS = ("率", "占比")


async def main(args: Args) -> Output:
    p = args.params
    cols = [c.strip() for c in str(p.get("columns") or "").split(",") if c.strip()]
    try:
        rows = json.loads(p.get("rows_json") or "[]")
    except Exception:
        rows = []

    if not cols or not rows:
        return {"metric_text": "无可用数据"}

    row = rows[0]
    cur, prev = {}, {}
    for i, name in enumerate(cols):
        val = row[i] if i < len(row) else None
        if name.startswith("本期"):
            cur[name[2:]] = to_num(val)
        elif name.startswith("上期"):
            prev[name[2:]] = to_num(val)

    lines = []
    for key in cur:
        c = cur.get(key)
        pv = prev.get(key)
        if c is None:
            continue
        if any(k in key for k in RATE_KEYS):
            if pv is None:
                lines.append("%s：本期 %.2f%%，上期 无" % (key, c))
            else:
                lines.append("%s：本期 %.2f%%，上期 %.2f%%，变化 %+.2f 个百分点"
                             % (key, c, pv, c - pv))
        else:
            if pv is None or pv == 0:
                lines.append("%s：本期 %s，上期 无，环比 无法计算" % (key, money(c)))
            else:
                lines.append("%s：本期 %s，上期 %s，环比 %+.1f%%"
                             % (key, money(c), money(pv), (c - pv) / pv * 100))

    return {"metric_text": "\n".join(lines)}
```

它输出长这样（用这份数据跑出来的真实结果）：

```
订单数：本期 10.00，上期 17.00，环比 -41.2%
销售额：本期 10,096.38，上期 19,202.27，环比 -47.4%
总件数：本期 12.00，上期 21.00，环比 -42.9%
客单价：本期 1,009.64，上期 1,129.55，环比 -10.6%
退款率：本期 8.33%，上期 28.57%，变化 -20.24 个百分点
新客占比：本期 70.00%，上期 41.18%，变化 +28.82 个百分点
```

> 「率 / 占比」走百分点差，不走环比——退款率从 28.57% 到 8.33%，说成"环比 -70.8%"是错的。

---

## 二、改「报表解读」节点

### 输入改成 4 个

| 变量名 | 值 |
|---|---|
| `question` | `开始 / question` |
| `metric_text` | `对齐指标 / metric_text` ← **新增** |
| `error` | `执行SQL / error` |
| `assumptions` | `安全校验 / assumptions` |

`columns`、`rows_json`、`row_count` 三个输入**删掉**（模型不再碰原始数组）。

### 系统提示词（整段替换）

```
你是经营月报的撰写人。下面给你的是已经对齐好的指标数据，
每行格式为「指标：本期 X，上期 Y，环比 Z%」。

【最高优先级铁律】
1. 直接使用指标数据里的数字，禁止自己重算，禁止调换本期与上期
2. 月报里出现的每个数字，都必须能在指标数据里逐字找到
3. 指标数据里没有的指标，不许出现在月报里
4. 不确定的直接不写，不许推测

【输出格式】
【{月份} 经营月报】

销售额 ¥X,XXX.XX（环比 X.X%）
订单数 X 单（环比 X.X%）
客单价 ¥XXX.XX（环比 X.X%）
退款率 X.X%（上期 X.X%）
新客占比 XX.X%（上期 XX.X%）

结论：一句话说清本期表现，指出最大变化项。

口径：……

【规则】
- 环比、百分点差一律照抄指标数据，不许重新计算
- 金额加千分位、两位小数，单位「元」
- 订单数、总件数取整，不带小数
- 百分之几的指标保留一位小数
- 率类指标写「上期 X.X%」，不写环比
- 不要输出 SQL，不要加结构标签
- error 非空时只输出「本期报表生成失败：<业务语言原因>」

【结论撰写要求】
必须先看「订单数」和「销售额」两个方向，再下结论：
- 销售额跌、订单数也跌 → 需求侧问题，订单量减少是主因
- 销售额跌、订单数涨 → 客单价下滑，结构问题
- 订单数跌、退款率高 → 履约问题
两个方向不一致时，以指标数据里的数字为准，不许自己推断方向。
不确定的写「需进一步分析」。
```

### 用户提示词（整段替换）

```
【用户问题】
{{question}}

【指标数据（已对齐，直接使用）】
{{metric_text}}

【错误信息】
{{error}}

【口径假设】
{{assumptions}}
```

---

## 三、重跑验收

```
file     = 示例_店铺订单_40行.xlsx
question = 出一份10月的经营月报
```

`report` 必须逐项对得上：

| 指标 | 期望 |
|---|---|
| 销售额 | ¥10,096.38，环比 **-47.4%** |
| 订单数 | **10 单**，环比 **-41.2%** ← 这次的重点 |
| 客单价 | ¥1,009.64，环比 **-10.6%** |
| 退款率 | 8.3%（上期 28.6%） |
| 新客占比 | 70.0%（上期 41.2%） |
| 结论 | **订单数和销售额都在跌 → 需求侧问题**（不是"订单数增长"） |
| 结尾 | 有「口径：」 |

只要出现「订单数 17 单」或「+70.0%」，说明对齐节点没接上或提示词没换。
