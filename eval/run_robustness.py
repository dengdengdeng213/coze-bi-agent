# -*- coding: utf-8 -*-
"""
泛化压力测试：把「换一份真实数据还准吗」变成一次可复现的实验
============================================================
诊断报告里最大的软肋是：结论来自一份 40 行、中文字段、干净的自造数据。
本脚本拿一份**故意做脏**的 1.2 万行英文表，回答三个问题：

  1. 天真做法（把原始值直接丢给 SQL 的 CAST）会错多少？错在哪？
  2. 加了清洗层之后，能不能算准？
  3. 哪些能力是「换个文件就没了」的？

跑法
    python data/make_stress_dataset.py      # 先生成数据（已生成可跳过）
    python eval/run_robustness.py

它会打印一张对照表：真值 / 天真值 / 清洗后，并逐项判定。
"""

import csv
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "metrics"))

import semantic_layer as SL  # noqa: E402

CSV = os.path.join(ROOT, "data", "orders_en_dirty.csv")
TRUTH = os.path.join(ROOT, "data", "orders_en_dirty.truth.json")


def load(cat):
    with open(CSV, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = [r for r in reader if r]
    return header, rows


def naive(header, rows):
    """天真做法：原样入表，让 SQL 的 CAST 去处理脏值。"""
    conn = sqlite3.connect(":memory:")
    conn.execute('CREATE TABLE t (%s)' % ",".join('"%s" TEXT' % h for h in header))
    conn.executemany('INSERT INTO t VALUES (%s)' % ",".join("?" * len(header)), rows)
    conn.commit()

    def one(sql):
        try:
            return conn.execute(sql).fetchone()[0]
        except Exception as e:
            return "ERR: %s" % e

    # 列名靠猜：真实场景里模型就是这么猜的
    oct_sales = one("""SELECT ROUND(SUM(CAST("Amount" AS REAL)),2) FROM t
                       WHERE "OrderDate" >= '2025-10-01' AND "OrderDate" < '2025-11-01'
                         AND "Status" IN ('已付款','已完成')""")
    oct_orders = one("""SELECT COUNT(DISTINCT "OrderID") FROM t
                        WHERE "OrderDate" >= '2025-10-01' AND "OrderDate" < '2025-11-01'
                          AND "Status" IN ('已付款','已完成')""")
    refund = one("""SELECT ROUND(100.0*SUM(CASE WHEN "Status"='已退款' THEN 1 ELSE 0 END)/COUNT(*),2)
                    FROM t WHERE "OrderDate" >= '2025-10-01' AND "OrderDate" < '2025-11-01'""")
    return {"oct_sales": oct_sales, "oct_orders": oct_orders, "oct_refund_rate": refund}


def cleaned(header, rows, cat):
    clean_rows, quality = SL.clean_table(header, rows, cat)
    conn = SL.build_db_from_clean(clean_rows, cat)
    cols, r = SL.run(conn, SL.render_pair_sql(cat, ["orders", "sales", "refund_rate"], "2025-10"))
    row = r[0]
    m = dict(zip(cols, row))
    return {"oct_sales": m["本期销售额"], "oct_orders": m["本期订单数"],
            "oct_refund_rate": m["本期退款率"]}, quality, clean_rows


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cat = SL.load_catalog(os.path.join(ROOT, "metrics", "metrics_catalog.json"))
    truth = json.load(open(TRUTH, encoding="utf-8"))
    header, rows = load(cat)

    print("=" * 78)
    print("泛化压力测试 · orders_en_dirty.csv（%d 行，英文列名 + 脏值）" % len(rows))
    print("=" * 78)
    print("表头：", ", ".join(header))

    mapping = SL.map_columns(header, cat)
    print("\n列名映射（catalog.schema_aliases）：")
    for role, col in mapping.items():
        print("  %-12s ← %s" % (role, col))
    lacks = [k for k in cat["columns"] if k not in mapping]
    if lacks:
        print("  未映射：", lacks)

    n = naive(header, rows)
    c, q, clean_rows = cleaned(header, rows, cat)

    print("\n" + "-" * 78)
    print("%-14s %14s %16s %14s" % ("指标", "真值", "天真做法(直接CAST)", "清洗后"))
    print("-" * 78)
    rows_out = []
    for k, label in (("oct_sales", "10 月销售额"), ("oct_orders", "10 月订单数"),
                     ("oct_refund_rate", "10 月退款率")):
        t, nv, cv = truth[k], n[k], c[k]
        def diff(x):
            try:
                return abs(float(x) - float(t))
            except Exception:
                return None
        dn, dc = diff(nv), diff(cv)
        mark_n = "✗" if (dn is None or dn > 0.05) else "✓"
        mark_c = "✗" if (dc is None or dc > 0.05) else "✓"
        print("%-14s %14s %10s %s %10s %s" % (
            label, t,
            nv if isinstance(nv, str) else "%.2f" % nv, mark_n,
            cv if isinstance(cv, str) else "%.2f" % cv, mark_c))
        rows_out.append((label, t, nv, cv))

    print("\n数据质量报告（清洗层产出）：")
    for k in ("rows_in", "rows_out", "dup_rows", "empty_amount", "negative_amount",
              "bad_date", "blank_new_customer"):
        print("  %-18s %s" % (k, q.get(k)))
    if q.get("unknown_status"):
        print("  %-18s %s" % ("unknown_status", q["unknown_status"]))

    # ---- 判定 ----
    print("\n" + "-" * 78)
    fails = []
    for label, t, nv, cv in rows_out:
        try:
            ok = abs(float(cv) - float(t)) <= 0.05
        except Exception:
            ok = False
        if not ok:
            fails.append(label)
    if fails:
        print("结论：%d 项不一致 → %s" % (len(fails), "、".join(fails)))
    else:
        print("结论：清洗后三项全部与真值一致 → 泛化链路可用")
    print("-" * 78)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
