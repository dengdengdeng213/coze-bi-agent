# -*- coding: utf-8 -*-
"""
一键自测
============================================================
跑完仓库里所有能跑的东西，汇总成一张表。任何一条 FAIL 返回非零退出码。

    python scripts/selftest.py
    python scripts/selftest.py --verbose     # 打印每条自测的完整输出

设计说明：
  用子进程逐个跑，而不是 import，原因是三个节点文件里都有
  `async def main(args: Args) -> Output`，扣子运行时才注入 Args/Output。
  子进程能完整模拟「粘进节点后直接运行」的环境。
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

STEPS = [
    ("D · 解析清洗", os.path.join(ROOT, "workflow_nodes", "D_parse_file.py"), "自测：", []),
    ("F · 执行SQL(同源)", os.path.join(ROOT, "workflow_nodes", "F_exec_sql.py"), "自测：", []),
    ("A · SQL 网关", os.path.join(ROOT, "workflow_nodes", "A_sql_guard.py"), "自测：", []),
    ("B · 贡献度三态", os.path.join(ROOT, "workflow_nodes", "B_contrib_fix.py"), "=== 正常月份", []),
    ("E · 对齐指标", os.path.join(ROOT, "workflow_nodes", "E_align_metrics.py"), "align_ok=True", []),
    ("C · 数字落地校验", os.path.join(ROOT, "workflow_nodes", "C_grounding_guard.py"), "自测：", []),
    ("语义层 · 基准比对", os.path.join(ROOT, "metrics", "semantic_layer.py"), "逐值比对", []),
    # --check：只复算不写文件，避免自测把 data/*.xlsx 改脏
    ("数据 · 基线自检", os.path.join(ROOT, "data", "rebuild_baseline.py"), "基线自检", ["--check"]),
    ("评测 · 回归", os.path.join(ROOT, "eval", "run_eval.py"), "已采集用例", []),
    ("泛化 · 脏数据压测", os.path.join(ROOT, "eval", "run_robustness.py"), "结论：", []),
]


def run(path, verbose, args=None):
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        cmd = [sys.executable, path] + list(args or [])
        p = subprocess.run(cmd, capture_output=True, env=env, cwd=ROOT)
    except Exception as e:
        return None, "启动失败：%s" % e
    out = (p.stdout or b"").decode("utf-8", "replace")
    err = (p.stderr or b"").decode("utf-8", "replace")
    if verbose:
        print(out)
        if err:
            print(err, file=sys.stderr)
    return p.returncode, out + err


def summary_line(name, out, marker):
    for line in out.splitlines():
        if marker in line:
            return line.strip()
    return ""


def main():
    verbose = "--verbose" in sys.argv
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    print("=" * 74)
    print("coze-bi-agent · 自测汇总")
    print("=" * 74)
    failed = 0
    for name, path, marker, args in STEPS:
        if not os.path.exists(path):
            print("  SKIP  %-18s 文件不存在" % name)
            failed += 1
            continue
        code, out = run(path, verbose, args)
        line = summary_line(name, out, marker)
        ok = (code == 0)
        # 评测脚本即使有待采集也返回 0；只要非零就算失败
        status = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print("  %-4s  %-18s %s" % (status, name, line[:80]))

    print("-" * 74)
    if failed:
        print("有 %d 项失败，逐条看：python <对应文件>，或加 --verbose 看完整输出" % failed)
    else:
        print("全部通过。改提示词/节点后，先跑这一条再提交。")
    print("-" * 74)
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
