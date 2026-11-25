# workflow_nodes · 代码节点实现

五个可直接粘进扣子代码节点的实现。都是 **Python 3.8+ 标准库**，无第三方依赖。
字母只是编号，不代表接入顺序（顺序见下表）。

| 文件 | 替换/新增 | 一句话 |
|---|---|---|
| `D_parse_file.py` | 替换「解析文件」 | 列名别名 + 金额/日期清洗 + 去重 + **data_quality** |
| `A_sql_guard.py` | 替换「安全校验」 | 词法白名单 + 表名白名单 + 危险函数 + **SQL 形态契约** |
| `F_exec_sql.py` | 替换「执行SQL」 | **与 D 同一套清洗**建表再执行，否则英文表会 `no such column` |
| `B_contrib_fix.py` | 替换「计算贡献度」 | 三态（正常 / 零基期 / 无数据）+ 结构化 `facts_json` |
| `E_align_metrics.py` | 替换「对齐指标」 | **先算后舍**（20.24 不是 20.3）+ 列不成对要报错 |
| `C_grounding_guard.py` | **新增**（解读之后） | 数字回溯 + 环比断言绑定 + 标签绑定 |

每个文件底部都有 `if __name__ == "__main__"` 自测，直接 `python 文件名.py` 可跑；
`python scripts/selftest.py` 会一次跑完十个检查项。

---

## 接入顺序（别跳）

```
① 解析文件        ← D_parse_file.py
② 生成SQL
③ 安全校验        ← A_sql_guard.py
④ 执行SQL         ← F_exec_sql.py   （必须与 D 同源，否则英文表查不到中文列名）
⑤ 计算贡献度      ← B_contrib_fix.py
   对齐指标        ← E_align_metrics.py
⑥ 解读
⑦ 数字落地校验     ← C_grounding_guard.py（新增节点）
⑧ 条件分支 ok=false → 重生成 / 收口
⑨ 结束
```

每接一个就跑一次 `python eval/run_eval.py`，把通过率变化写进 commit message。

---

## D · 解析文件 + 清洗

### 节点配置

| 项 | 值 |
|---|---|
| 输入 `file` | 开始 / `file`（扣子给的带签名链接） |
| 输出 | `schema_text` `col_count` `row_count` `parse_ok` `parse_err` `file_type` `data_quality` `quality_json` |

**新增的两个输出要往下游传**：`data_quality` 给解读节点（首句说明剔除了什么），
`quality_json` 给结束节点（排障用）。

### 它修的是什么

本地压测（12,240 行英文脏表）：不清洗时 10 月销售额 **242,324.49**，真值 **432,066.70**，少算 43.9%，且不报错。
原因：SQLite 把 `"1,234.56"` CAST 成 `1.0`、`"¥2,345.67"` CAST 成 `0.0`。

### 自测（3/3）

```
[PASS] 中文干净表（40 行）        行=40   列=8 类型=csv
[PASS] 中文 xlsx（inlineStr）    行=40   列=8 类型=xlsx
[PASS] 英文脏表（12,240 行）      行=11292 列=8 类型=csv
       质量：原始 12240 行，有效 11292 行；剔除：重复行 240、金额为空 331、
             负金额 377（按退款/冲红剔除）、新客标识为空 574
```

> xlsx 解析走的是标准库 `zipfile` + XML，同时支持 `sharedStrings` 和 `inlineStr` 两种存法
> —— 你现在的测试文件就是 `inlineStr`，只认 sharedStrings 的实现会读不出来。

---

## F · 执行SQL（必须与 D 同源）

### 节点配置

| 项 | 值 |
|---|---|
| 输入 `file` | 开始 / `file` |
| 输入 `sql` | 安全校验 / `sql` |
| 输出 | `columns` `rows_json` `row_count` `error` `preview_rows` `data_quality` |

### 为什么非改不可

执行SQL 是独立代码节点，自己下载文件、自己建表。只换解析节点的话：

```
解析层 schema：订单号 / 下单日期 / 金额   （D 已把英文列名映射成中文）
执行层建表：OrderID / OrderDate / Amount  （旧版原样入表）
→ SQL 里的 "订单号" 不存在 → no such column: 订单号
```

所以 F 把 D 的读源 / 解析 / 清洗函数**逐字复制**过来，建一张中文标准列名的表再执行。
自测里有一条专门比对：同一文件，D 的 `row_count` 必须等于 F 清洗后的有效行数（40/40、11292/11292）。

### 额外加的两道防护

| 防护 | 行为 |
|---|---|
| 非 SELECT | `error="只允许 SELECT 语句（当前：DROP TABLE …）"`，不执行 |
| 结果 > 1000 行 | 截断并提示「请让用户改成聚合查询」，避免把 token 打爆 |

### 自测（7/7）

```
[PASS] 中文40行 · 品类排名        rows=6  值=13470.37
[PASS] 英文脏表 · 10月销售额      rows=1  值=432066.70    ← 与真值一致
[PASS] 中文xlsx · 品类排名        rows=6  值=13470.37
[PASS] 与 D 一致：orders_cn_40.csv      D=40 / F=40
[PASS] 与 D 一致：orders_en_dirty.csv   D=11292 / F=11292
[PASS] 空 SQL：error=SQL 为空
[PASS] 非 SELECT：error=只允许 SELECT 语句
```

---

## A · SQL 网关

### 节点配置

| 项 | 值 |
|---|---|
| 输入 `sql_json` | 生成SQL / `sql_json` |
| 输入 `contract` | 固定值：`file_query`=`free`，`anomaly_diag`=`dim_cur_prev`，`report_gen`=`pair_metrics` |
| 输出 | `ok`(Boolean) `sql`(String) `errors`(String) `tables_used`(String) `assumptions`(String) `contract_ok`(Boolean) |

### 为什么换掉黑名单

| 现状 | 后果 |
|---|---|
| 关键词子串匹配 | 英文列 `created_at` / `updated_at` / `deleted_flag` 命中 `create/update/delete` → 真实业务表直接跑不通 |
| 只判「是不是 SELECT」 | 不判形态：`anomaly_diag` 要求 3 列，给 4 列时多出的列被静默丢弃，贡献度按错的列算 |
| 不判表名/函数 | `sqlite_master`、`readfile()`、`load_extension()` 全都能过 |

### 自测（12/12）

```
[PASS] 合法取数            ok=True
[PASS] 英文列名不再误杀      ok=True
[PASS] 堆叠语句            ok=False 只允许单条语句；出现禁止关键字：drop
[PASS] 注释绕过            ok=True
[PASS] 读系统表            ok=False 只能查询 user_data 表（发现：sqlite_master）
[PASS] UNION 越权          ok=False 只能查询 user_data 表（发现：sqlite_master）
[PASS] 文件读取函数         ok=False 出现禁止函数：readfile()
[PASS] 扩展加载            ok=False 出现禁止函数：load_extension()
[PASS] 形态：3列通过        ok=True
[PASS] 形态：4列拦截        ok=False 异动拆解 SQL 必须是 3 列（维度/本期/上期），当前 4 列
[PASS] 形态：月报奇数列表     ok=False 月报 SQL 的指标列必须成对出现（本期+上期），当前 3 列
[PASS] 形态：月报带 GROUP BY 拦截 ok=False 月报 SQL 不允许 GROUP BY（必须只出 1 行）
```

---

## B · 计算贡献度

### 节点配置

| 项 | 值 |
|---|---|
| 输入 | `rows_json` ← 执行SQL；`columns` ← 执行SQL |
| 输出 | `contrib_text` `facts_json` `cur_total` `prev_total` `total_rate` `dim_count` `state` `main_dim` `main_share` |

### 修掉的四个缺口

| 现状问题 | 修复后 |
|---|---|
| `prev_total` 为 0 → `rate = 0.0` → 输出「+0.00%」 | `state=zero_base`，明确说「无法计算」 |
| 本期上期都为空 → 「本期 0.00，上期 0.00」 | `state=no_data`，提示确认时间段 |
| `change == 0` → 方向落到「涨幅」 | 方向改为「持平」 |
| 主因取 `min(change)`，可能选到反向抵消项 | 只在同向维度里取，无同向时明说「各维度互相抵消」 |

---

## E · 对齐指标

### 节点配置

| 项 | 值 |
|---|---|
| 输入 `columns` | 执行SQL / `columns` |
| 输入 `rows_json` | 执行SQL / `rows_json` |
| 输入 `period_cur` / `period_prev` | 生成SQL 的 `sql_json` 里取（可选，用于 facts_json） |
| 输出 | `metric_text` `facts_json` `align_ok` `align_err` `metric_count` |

### 修掉的三个坑

| 现状 | 修复后 |
|---|---|
| 百分点差用**四舍五入后的值**再相减（8.3 − 28.6 = −20.3） | 用原始值算完再舍入：**−20.24** |
| 列不成对时静默丢弃，没人知道 | `align_ok=false` + 具体哪几列没配上 |
| 只出文本，下游校验器拿不到结构化数字 | 同时输出 `facts_json`（供 C 用） |

> `align_ok=false` 时不要继续走解读，直接回「该时间段没有数据」或「上一环节输出异常」。

### 自测

```
=== 正常月报 ===
订单数：本期 10，上期 17，环比 -41.2%
销售额：本期 10,096.38，上期 19,202.27，环比 -47.4%
客单价：本期 1,009.64，上期 1,129.55，环比 -10.6%
退款率：本期 8.33%，上期 28.57%，变化 -20.24 个百分点   ← 不是 20.3
新客占比：本期 70.00%，上期 41.18%，变化 +28.82 个百分点

=== 列不成对 ===
align_ok=True err=只有本期没有上期：同比销售额、订单数

=== 空数据 ===
align_ok=False err=所有指标值都为空：该时间段没有数据
```

---

## C · 数字落地校验

### 节点配置

| 项 | 值 |
|---|---|
| 输入 `answer` | 解读节点输出 |
| 输入 `facts_json` | 计算贡献度 / 对齐指标 的 `facts_json`（推荐） |
| 输入 `metric_text` | 没有 facts_json 时降级解析 |
| 输入 `period` | 如 `2025-10|2025-09`，用于放行日期数字 |
| 输出 | `ok`(Boolean) `violations`(String) `report`(String) `ungrounded`(String) |

### 条件分支

```
ok == true  → 结束，返回 answer
ok == false → ① 重生成一次（把 violations 拼进提示词）
              ② 仍失败 → 返回「本次结果未通过数据校验，建议换个问法或缩小范围」
```

### 自测（5/5）

```
[PASS] 正确月报            ok=True
[PASS] 文档记录的事故月报    ok=False  环比数值与数据不符：订单数 写作 +70.0%，应为 -41.2%
                                    本期/上期疑似错位：订单数 后面紧跟 17，等于上期值（本期应为 10）
[PASS] 正确归因            ok=True
[PASS] 幻觉归因            ok=False  未经数据支撑的数字：73.1
[PASS] 拒答（无数字）       ok=True
```

### 它挡不住什么（要诚实）

- 「数字对但因果说反」—— 例如销售额与订单数都跌，却说「订单数增长」。
  这需要 facts 里把方向也结构化（B 已输出 `side` / 反向抵消项），并在提示词里禁止推断。
- 「换了同义表述」—— 它是数字与标签的检查，不是语义等价检查。

---

## 常见接错

| 现象 | 原因 |
|---|---|
| `facts_json` 解析为空，校验永远 ok | B 补丁的 `facts_json` 输出没绑定，或类型被设成 Object 而不是 String |
| 校验把正确月报判成错 | `period` 没传，日期里的年月日被当成结论数字 |
| 月报永远是「生成失败」 | 条件分支把 `ok` 绑成了字符串 `"false"` |
| SQL 网关误杀正常查询 | `contract` 填错（例如 `file_query` 填了 `pair_metrics`） |
