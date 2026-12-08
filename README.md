# AI 经营数据分析 Agent

<!-- LINKS:START -->
**[▶ 在线试用](https://www.coze.cn/store/agent/7710872083810680895?bot_id=true)**　｜　**[GitHub](https://github.com/dengdengdeng213/coze-bi-agent)**
<!-- LINKS:END -->

![selftest](https://github.com/dengdengdeng213/coze-bi-agent/actions/workflows/ci.yml/badge.svg)

> 把 Excel 丢进来，用中文问「哪个品类卖得最好」「10 月为什么跌了」「出份月报」，拿到**带口径、可回溯**的结论。
> 核心不是「让大模型写 SQL」，是**让它不能编**：数字由代码算，模型只负责说人话，输出再过一道数字回溯闸门。

### 30 秒试一次

1. 点上面的 **[▶ 在线试用](https://www.coze.cn/store/agent/7710872083810680895?bot_id=true)**
2. 上传仓库里的示例数据 [`data/orders_cn_40.csv`](data/orders_cn_40.csv)（40 行中文订单表，2.4 KB）
3. 依次问这三句：
   - `哪个品类卖得最好` → 期望 **数码 13,470.37**
   - `10 月为什么跌了` → 期望 **环比 −47.42%**，主因数码 −5,160.79（占 56.7%）
   - `出一份 10 月的经营月报` → 期望销售额 **10,096.38**、订单 **10**、退款率 **8.33%**（上期 28.57%）

> 这些数字都能在仓库里复算：`python eval/run_eval.py`。

![架构](docs/img/architecture.png)

| 项目状态 | |
|---|---|
| 形态 | 扣子 Coze｜单 Agent + 3 条工作流（取数问答 / 异动归因 / 经营月报） |
| 节点 | 23 个，其中 9 个是同一份共享执行层（解析 / 校验 / 执行）复制三份 |
| 线上实测 | 2026-11-24：8 条验收 + 注入 + 空月份，**11 条真实回答全部通过**；回归评测 13/13（见 `docs/07_线上实测记录.md`） |
| 泛化压测 | 12,240 行英文脏数据：**不做清洗层销售额少算 43.9%**，加清洗层后与真值逐值一致（见 `docs/08_泛化压力测试.md`） |
| CI | GitHub Actions：push 时跑 `python scripts/selftest.py`（Py3.8 / 3.11） |
| 数据 | 40 行人造基线（可复现）；真实数据接入见 Roadmap |
| 依赖 | Python 3.8+，仅标准库 |

---

## 它解决什么问题

业务同学要看数，得排期等数据组写 SQL，平均两天。这个 Agent 让人直接上传 CSV/Excel，用中文问数，拿到**带统计口径**的答案；遇到算不了的指标（如缺用户 ID 时的复购率）会**明确说算不了**，而不是给一个看起来合理的数。

三条工作流共用一套执行层，差异只在两处：生成什么形态的 SQL、怎么解读结果。

| 工作流 | 节点 | 干什么 | 典型提问 |
|---|---:|---|---|
| `file_query` | 7 | 取数问答 | 哪个品类卖得最好 / 10 月销售额多少 |
| `anomaly_diag` | 8 | 异动归因（含贡献度计算） | 10 月为什么跌了 / 哪个因素影响最大 |
| `report_gen` | 8 | 经营月报（含指标对齐） | 出一份 10 月的经营月报 |

节点级链路见 `docs/img/flow_*.png`，逐节点输入输出见 [docs/02_全流程说明.md](docs/02_全流程说明.md)。

---

## 三个设计决策（这才是这个项目的重点）

### 1. 计算与表达分离

大模型做多步算术错误率高，而贡献度是归因结论的命根子 —— 一旦算错，结论方向会整体反转。

- SQL 只负责拆维度、出「本期 / 上期」两列；
- 贡献度、环比、百分点差**全部由代码节点算**；
- 模型只把算好的数字翻译成人话。

> 这不是理论推演。项目发生过一次事故：月报 12 个指标由模型自行对齐，它把上期订单数（17）当成本期，算出「+70.0%」，结论整套反过来 —— 真实是 **-41.2%**。修法就是加一个「对齐指标」代码节点，把对齐和算式固定下来。
> 复盘见 [docs/12_report_gen_对齐指标修复.md](docs/12_report_gen_对齐指标修复.md)。

### 2. 口径唯一：指标语义层

原来「有效订单」在两条工作流里有两套定义（黑名单 `NOT IN ('已退款','待付款')` vs 白名单 `IN ('已付款','已完成')`）。数据里只有 4 种状态时两者等价，一旦出现「已取消」就会给出两个不同的销售额 —— 而且都「看起来对」。

现在口径进 catalog，SQL 由模板渲染，模型不再写 `WHERE`：

```json
"sales": {
  "name": "销售额",
  "expr": "SUM(CASE WHEN {pred} THEN CAST(\"{amount}\" AS REAL) END)",
  "filter": "valid",
  "required": ["amount", "status"],
  "definition": "有效订单的金额求和"
}
```

缺字段的指标（复购率缺 `user_id`、毛利缺 `cost`）在渲染前就拒答，不依赖模型自觉。
见 [metrics/metrics_catalog.json](metrics/metrics_catalog.json) 与 [metrics/semantic_layer.py](metrics/semantic_layer.py)。

### 3. 输出侧的数字回溯闸门

提示词里的「禁止编造」是概率性的。所以加一道确定性检查（[workflow_nodes/C_grounding_guard.py](workflow_nodes/C_grounding_guard.py)）：

1. **数字落地**：答案里每个数字都必须能在 facts 或由 facts 可推导的值（环比、百分点差、四舍五入变体）里找到；
2. **断言绑定**：「环比 +X%」拿它所在那句的主语指标去核对，不用全局数值碰运气；
3. **标签绑定**：「指标名 → 后面那个数字」必须配对，`订单数 17`（等于上期值且没写「上期」）判为错位。

自测直接复现了两次真实事故：

```
[PASS] 正确月报           ok=True
[PASS] 文档记录的事故月报   ok=False  环比数值与数据不符：订单数 写作 +70.0%，应为 -41.2%
                                    本期/上期疑似错位：订单数 后面紧跟 17，等于上期值（本期应为 10）
[PASS] 正确归因           ok=True
[PASS] 幻觉归因           ok=False  未经数据支撑的数字：73.1
```

---

## 快速开始

```bash
# 1. 本地自测（三个代码节点，共 22 例）
python workflow_nodes/A_sql_guard.py      # SQL 网关：词法白名单 + 形态契约
python workflow_nodes/B_contrib_fix.py    # 贡献度：正常 / 零基期 / 无数据 三态
python workflow_nodes/C_grounding_guard.py # 数字落地校验

# 2. 指标语义层：渲染月报 SQL 并与验收基准逐值比对
python metrics/semantic_layer.py

# 3. 回归评测（期望值从原始 CSV 现算，不手抄）
python eval/run_eval.py

# 3b. 泛化压力测试（12,240 行英文脏数据：清洗层 vs 直接 CAST）
python data/make_stress_dataset.py
python eval/run_robustness.py

# 4. 用扣子 API 自动采集回答（需 PAT / BOT_ID）
python eval/collect_answers.py --only A1 A2 B1
```

一键跑全部自测：

```bash
python scripts/selftest.py
```

---

## 目录

```
.
├─ docs/
│  ├─ 01_架构.md              架构、数据流、设计取舍
│  ├─ 02_全流程说明.md         逐节点输入输出（原项目说明书）
│  ├─ 03_事故复盘.md           4 次真实事故：现象 / 根因 / 修法 / 现在怎么防
│  ├─ 04_评测方法.md           评测集设计、断言类型、如何加用例
│  ├─ 05_发布与演示.md         发布勾选清单 + 40 秒演示脚本
│  ├─ 06_Git与GitHub.md        Git/GitHub 配置、推送、常踩的坑
│  ├─ 12_report_gen_对齐指标修复.md
│  ├─ history_11_report_gen_v1.md   历史版本（7 节点），仅存档
│  └─ img/                    架构图与三张节点图
├─ prompts/                   三条工作流的人设与解读提示词
├─ workflow_nodes/            可直接粘进扣子代码节点的实现
├─ metrics/                   指标语义层（catalog + 渲染器）
├─ eval/                      回归评测 + 回答采集 + 已采集答案
├─ data/                      40 行基线数据 + 复现脚本
└─ scripts/selftest.py        一键自测
```

---

## 数据与口径

- `data/orders_cn_40.csv`：**人造基线**（`random.seed(7)` 可复现），仅用于回归，不代表业务真实性；生成脚本里那行「数码 ×0.45」就是「10 月下滑」的来源，已在代码注释中标出。
- 口径定义（有效订单、退款率分母、贡献度、环比）见 [docs/02_全流程说明.md](docs/02_全流程说明.md) 第 11 章，与 `metrics_catalog.json` 一一对应。
- 基线自检：`python data/rebuild_baseline.py` 会重算并校验 10 月销售额 10,096.38 / 9 月 19,202.27，不一致直接退出非零。

---

## 已知限制（面试时主动说）

- 只支持单表、单文件；多表 JOIN、多文件对比尚未支持。
- 结果层未做大小保护：明细查询超过 50 行会被截断/变慢（Roadmap P1）。
- 多轮追问依赖改写节点（`prompts/` 见 Roadmap），当前工作流本身无状态。
- 零基期与空月份已在代码节点处理（三态），但解读层提示词仍需同步（Roadmap P0）。
- 数据规模：内存 SQLite + 文件下载，千行级可用；万行级需换 DuckDB。

## Roadmap

- [ ] 接真实数据（UCI Online Retail II / Olist），3 份异构文件验证泛化
- [ ] 评测集扩到 30 条（含多轮、拒答、注入），输出通过率曲线
- [ ] 结构化路由（intent + 参数抽取）替换人设里的 6 条 if，算路由混淆矩阵
- [ ] 多轮改写节点
- [ ] 数据质量门禁（重复单号 / 空金额 / 日期格式混杂）
- [ ] 结果摘要化 + 解析结果复用（月报 133s → 40s）
- [ ] 请求日志（路由命中 / 耗时 / token / 是否拦截）
- [ ] 对比实验：裸 LLM 生成 SQL vs 语义层模板
- [ ] 服务化：FastAPI + DuckDB + 前端图表 + Docker

---

## 致谢与出处

工作流搭建在扣子（Coze）上；节点代码、语义层、校验器、评测脚本为本仓库自有实现。
事故复盘中的数字（10,096.38 / -47.42% / 56.7%）均可由 `data/` 下数据复算，命令见「快速开始」。
