# prompts · 提示词存放说明

| 文件 | 对应节点 | 版本 | 来源 |
|---|---|---|---|
| `01_persona.md` | 智能体「人设与回复逻辑」 | 最终版 | 原项目 `01_人设提示词_最终版.txt` 原文 |
| `03_interpret_anomaly.md` | `anomaly_diag` → 归因解读 | 修订版（贡献度不带负号） | 原项目 `12_归因解读_系统提示词_修订版.txt` 原文 |
| `02_generate_sql_anomaly.md` | `anomaly_diag` → 生成拆解SQL | **待补** | 原文未存档，见下方「待补清单」 |
| `04_generate_sql_report.md` | `report_gen` → 生成报表SQL | 现行 | 原项目 `11_report_gen_节点配置.md` 内嵌，已抽出 |
| `05_interpret_report.md` | `report_gen` → 报表解读 | 现行 | 原项目 `13_report_gen_修复_指标对齐节点.md` 内嵌，已抽出 |
| `06_generate_sql_file_query.md` | `file_query` → 生成SQL | **待补** | 同 02 |

## 为什么有一半是「待补」

这个仓库只收**已经跑过、且原文可查**的提示词。`file_query` 与 `anomaly_diag` 的生成节点提示词在文档里只有要点描述，
没有原文（原文在扣子线上）。**不凭记忆重写提示词** —— 那会让仓库和线上不一致，比缺文件更糟。

补齐方式（10 分钟）：打开扣子对应节点，复制文本框，粘进对应文件，顶部加一行 `<!-- 来源：扣子线上节点，导出日期 YYYY-MM-DD -->`。

## 改提示词的三条规矩

1. **一个提示词只改一处地测**。改完跑 `python eval/run_eval.py`，通过率变化写进 commit message。
2. **提示词里不许出现具体数字、日期、品类名**。占位符用 `<本期起始日>` `<有效状态>` `<维度名>`。
   反例（现存问题）：`report_gen` 的示例 SQL 里写死了 `'2025-10-01'` 和 `'已付款','已完成'`，
   换一份 2024 年的数据，这段就是最容易被照抄的东西。
3. **提示词里要求的信息，facts 必须提供**。
   反例（现存问题）：`03_interpret_anomaly.md` 要求「区分量跌/价跌」「退款率异常」，但拆解 SQL 只输出金额三列，
   模型拿不到订单数与退款率 —— 这类规则写了等于没写，只会增加幻觉概率。

## 待办

- [ ] 补 `02_generate_sql_anomaly.md` / `06_generate_sql_file_query.md` 原文
- [ ] 从 `04_generate_sql_report.md` 删除硬编码日期与状态，换占位符
- [ ] 从 `03_interpret_anomaly.md` 删除「量跌/价跌」「退款率」两条规则，或让 facts 提供对应字段
- [ ] 每条提示词末尾加「输出前自检」清单（现有 `report_gen` 已有，对齐到其余两条）
