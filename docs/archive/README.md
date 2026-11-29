# 归档区（历史版本，不作为当前口径）

这里放的是**改造前的设计稿与初版交付物**，只为「能追溯」而留，日常不看。
当前口径一律以仓库根目录的 `prompts/`、`workflow_nodes/`、`docs/`、`metrics/`、`eval/` 为准。

| 文件 | 来源 | 为什么留 |
|---|---|---|
| `patch_D_路由分类器.md` | 早期交付包 `patches/` | P1-3「结构化路由」的设计稿，代码还没写，思路在这 |
| `patch_E_多轮改写.md` | 早期交付包 `patches/` | P1-4「多轮改写节点」的设计稿，同上 |
| `selftest_log_初版.txt` | 早期交付包 | 改造前的自测输出，可作「改前/改后」对照证据 |
| `原始交付_文件说明.txt` | 第一版流程图交付包 | 说明原始项目结构的来源 |
| `收尾清单_下一步.md` | 初版项目包 | 当时的待办清单（已被 `docs/11_进度快照.md` 取代） |
| `人设提示词_最终版.txt` | 初版项目包 | 人设原文；当前版本在 `prompts/01_persona.md` |
| `验收用例_v1.md` | 初版项目包 | 9 条验收的最初版本；当前在 `eval/answers/answers.json` + `docs/07` |
| `全流程说明.docx` | 初版项目包 | 只有 docx 形态的说明，仓库其他地方是 md 版 |
| `report_gen_节点配置_v1.md` | 初版项目包 | 月报工作流的旧节点配置，可对照现在的 `docs/10_节点装配单.md` |
| `归因解读_系统提示词_v1.txt` | 初版项目包 | 归因提示词旧版，可对照 `prompts/03_interpret_anomaly.md` |
| `report_gen_对齐指标修复_v1.md` | 初版项目包 | 「对齐指标」那次修复的第一版方案，现由 `E_align_metrics.py` 实现 |
| `rebuild_testdata.py` | 初版项目包 | 40 行基线数据的生成脚本；当前版本在 `data/rebuild_baseline.py` |

## 已丢弃（与仓库内容重复，删前做过 hash 比对）

| 桌面文件 | 与仓库哪份相同 |
|---|---|
| `01_全流程图_总览.png` | `docs/img/architecture.png`（MD5 一致） |
| `02/03/04_*_节点图.png` | `docs/img/flow_*.png` |
| `03_全流程说明.md` | `docs/02_全流程说明.md`（MD5 一致） |
| `示例_店铺订单_40行.csv` | `data/orders_cn_40.csv`（MD5 一致） |
| `示例_店铺订单_40行.xlsx` | `data/orders_cn_40.xlsx` |
| `10_anomaly_diag_节点6_计算贡献度.py` | `workflow_nodes/B_contrib_fix.py`（新版） |
| `A/B/C_*.py`（诊断包 patches） | `workflow_nodes/A/B/C_*.py`（新版） |
| `00_诊断报告.md` / `01_升级路线图.md` / `02_简历与面试改写.md` | `docs/03` `docs/09` `docs/05` 的合并版 |

> 被删的桌面临时目录：`扣子经营分析助手_诊断与升级`、`扣子经营分析助手_流程图与说明`、`扣子AI经营分析助手项目`
> 删除方式：进回收站，误删可从回收站还原。
