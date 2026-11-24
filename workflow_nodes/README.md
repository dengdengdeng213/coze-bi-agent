# workflow_nodes · 代码节点实现

三个可直接粘进扣子代码节点的实现。都是 **Python 3.8+ 标准库**，无第三方依赖。

| 文件 | 替换/新增 | 一句话 |
|---|---|---|
| `A_sql_guard.py` | 替换「安全校验」 | 词法白名单 + 表名白名单 + 危险函数 + **SQL 形态契约** |
| `B_contrib_fix.py` | 替换「计算贡献度」 | 三态（正常 / 零基期 / 无数据）+ 结构化 `facts_json` |
| `C_grounding_guard.py` | **新增**（解读之后） | 数字回溯 + 环比断言绑定 + 标签绑定 |

每个文件底部都有 `if __name__ == "__main__"` 自测，直接 `python 文件名.py` 可跑。

---

## 接入顺序（别跳）

```
① 解析文件
② 生成SQL
③ 安全校验      ← A_sql_guard.py
④ 执行SQL
⑤ 计算贡献度 / 对齐指标  ← B_contrib_fix.py（贡献度）；对齐指标需补 facts_json 输出
⑥ 解读
⑦ 数字落地校验   ← C_grounding_guard.py（新增节点）
⑧ 条件分支 ok=false → 重生成 / 收口
⑨ 结束
```

每接一个就跑一次 `python eval/run_eval.py`，把通过率变化写进 commit message。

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
