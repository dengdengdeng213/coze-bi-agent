# -*- coding: utf-8 -*-
"""
指标语义层（semantic layer）· 参考实现
============================================================
一句话：把「口径」从提示词搬到代码里。

现在这套系统的口径是这样产生的：
  模型读 schema → 即兴写 SQL → 即兴决定「有效订单怎么定义」→ 即兴决定
  「退款率分母含不含待付款」→ 解读层再即兴解释一遍。
结果：同一份文件，「10 月销售额」在 file_query 里用 NOT IN ('已退款','待付款')
      （黑名单），在 report_gen 里用 IN ('已付款','已完成')（白名单）。
      两份写法在出现「已取消」「售后中」这类新状态时会给出两个不同的数。
      这不是模型不听话，是系统里根本没有「口径」这个东西。

语义层把每个指标的 definition / required / filter / 小数位 写进 catalog，
SQL 由模板渲染，模型不再写 WHERE 条件：
  · 缺字段 → 渲染前就拒答（复购率缺 user_id、毛利缺 cost）；
  · 口径唯一 → 三条工作流共用同一份 catalog；
  · 可测试 → 每个指标都能单元测试，不必跑 LLM。

本文件不依赖第三方库，可直接放进扣子代码节点（或在 FastAPI 服务里复用）。
"""

import csv
import json
import os
import sqlite3
from datetime import date


# ----------------------------- 目录 -----------------------------
def load_catalog(path=None, obj=None):
    if obj is not None:
        return obj
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def available_metrics(cat, columns):
    """columns: 实际文件里存在的列名集合（中文原名）。返回 (可用, 缺失)。"""
    cols = set(columns)
    ok, missing = [], {}
    for mid, m in cat["metrics"].items():
        need = [cat["columns"].get(k, k) for k in m.get("required", [])]
        lack = [c for c in need if c not in cols]
        if not lack:
            if m.get("expr"):
                ok.append(mid)
        else:
            missing[mid] = lack
    return ok, missing


# ----------------------------- 期间 -----------------------------
def month_range(ym):
    y, m = [int(x) for x in str(ym).split("-")]
    start = date(y, m, 1)
    end = date(y + (m == 12), (m % 12) + 1, 1)
    return start.isoformat(), end.isoformat()


def prev_month(ym):
    y, m = [int(x) for x in str(ym).split("-")]
    return "%04d-%02d" % (y - 1, 12) if m == 1 else "%04d-%02d" % (y, m - 1)


def period_cmp(col, rng):
    """日期用字符串比较，不用 MONTH()/YEAR()——这是全项目统一的一条规则。"""
    return '"{c}" >= \'{a}\' AND "{c}" < \'{b}\''.format(c=col, a=rng[0], b=rng[1])


# ----------------------------- 渲染 -----------------------------
def _status_in(cat):
    return ",".join("'%s'" % s for s in cat["status"]["valid"])


def row_pred(cat, rng, filter_kind):
    d = cat["columns"]["date"]
    p = period_cmp(d, rng)
    if filter_kind == "valid":
        p += ' AND "%s" IN (%s)' % (cat["columns"]["status"], _status_in(cat))
    return p


def expr_for(cat, mid, rng, _stack=None):
    """递归展开指标表达式（客单价 = 销售额 / 订单数）。"""
    _stack = _stack or []
    if mid in _stack:
        raise ValueError("指标表达式存在循环引用：%s" % "->".join(_stack + [mid]))
    m = cat["metrics"][mid]
    if not m.get("expr"):
        raise ValueError("指标 %s 不可计算（缺少 %s）"
                         % (m["name"], "、".join(m.get("required", []))))
    pred = row_pred(cat, rng, m.get("filter", "valid"))
    e = m["expr"].replace("{pred}", pred)
    for key, col in cat["columns"].items():
        e = e.replace("{%s}" % key, col)
    # 展开对其他指标的引用
    for other in cat["metrics"]:
        token = "{%s}" % other
        if token in e:
            e = e.replace(token, "(%s)" % expr_for(cat, other, rng, _stack + [mid]))
    return e


def render_pair_sql(cat, metric_ids, cur_ym):
    """月报用：只出 1 行，每个指标「本期 + 上期」两列。"""
    prev_ym = prev_month(cur_ym)
    cur_rng, prev_rng = month_range(cur_ym), month_range(prev_ym)
    cols = []
    for mid in metric_ids:
        m = cat["metrics"][mid]
        d = int(m.get("decimals", 2))
        cols.append('ROUND(%s, %d) AS 本期%s' % (expr_for(cat, mid, cur_rng), d, m["name"]))
        cols.append('ROUND(%s, %d) AS 上期%s' % (expr_for(cat, mid, prev_rng), d, m["name"]))
    return "SELECT\n  " + ",\n  ".join(cols) + '\nFROM "%s"' % cat["table"]


def render_dim_sql(cat, dim_col, metric_id, cur_ym):
    """异动归因用：固定 3 列 —— 维度 / 本期 / 上期。"""
    prev_ym = prev_month(cur_ym)
    cur_rng, prev_rng = month_range(cur_ym), month_range(prev_ym)
    return ('SELECT "%s" AS 维度,\n'
            '       ROUND(%s, 2) AS 本期,\n'
            '       ROUND(%s, 2) AS 上期\n'
            'FROM "%s"\n'
            'GROUP BY "%s"') % (
        dim_col, expr_for(cat, metric_id, cur_rng), expr_for(cat, metric_id, prev_rng),
        cat["table"], dim_col)


def render_rank_sql(cat, dim_col, metric_id, cur_ym, top=10):
    """取数用：按维度排名。"""
    rng = month_range(cur_ym) if cur_ym else None
    e = expr_for(cat, metric_id, rng) if rng else None
    if rng is None:
        # 全量期：用一个覆盖全部日期的区间
        e = expr_for(cat, metric_id, ("0000-01-01", "9999-12-31"))
    return ('SELECT "%s" AS 维度, ROUND(%s, 2) AS 值\n'
            'FROM "%s"\nGROUP BY "%s"\nORDER BY 值 DESC\nLIMIT %d') % (
        dim_col, e, cat["table"], dim_col, top)


# ----------------------------- 执行 -----------------------------
def build_db(csv_path, table="user_data", encoding="utf-8-sig"):
    conn = sqlite3.connect(":memory:")
    with open(csv_path, "r", encoding=encoding, newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        rows = [r for r in reader if r]
    cols = ",".join('"%s"' % h for h in header)
    conn.execute('CREATE TABLE "%s" (%s)' % (table, ",".join('"%s" TEXT' % h for h in header)))
    conn.executemany('INSERT INTO "%s" (%s) VALUES (%s)' % (table, cols, ",".join("?" * len(header))), rows)
    conn.commit()
    return conn, header, len(rows)


def run(conn, sql):
    cur = conn.execute(sql)
    cols = [d[0] for d in cur.description]
    return cols, [list(r) for r in cur.fetchall()]


def fmt(v, decimals=2):
    if v is None:
        return "—"
    if decimals == 0:
        return "{:,.0f}".format(float(v))
    return "{:,.2f}".format(float(v))


def metric_text(cat, cols, row):
    """与 report_gen「对齐指标」节点同款输出格式。"""
    cur, prev = {}, {}
    for i, name in enumerate(cols):
        v = row[i] if i < len(row) else None
        if name.startswith("本期"):
            cur[name[2:]] = v
        elif name.startswith("上期"):
            prev[name[2:]] = v
    lines = []
    for name, c in cur.items():
        p = prev.get(name)
        dec = 0 if any(k in name for k in ("订单数", "总件数")) else 2
        if any(k in name for k in ("率", "占比")):
            lines.append("%s：本期 %s%%，上期 %s%%，变化 %s 个百分点"
                         % (name, fmt(c, 2), fmt(p, 2),
                            "%+.2f" % ((c or 0) - (p or 0)) if p is not None else "—"))
        else:
            if p in (None, 0):
                lines.append("%s：本期 %s，上期 %s，环比 无法计算" % (name, fmt(c, dec), fmt(p, dec)))
            else:
                lines.append("%s：本期 %s，上期 %s，环比 %+.1f%%"
                             % (name, fmt(c, dec), fmt(p, dec), (c - p) / p * 100))
    return "\n".join(lines)


# ----------------------------- 自测 -----------------------------
if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(os.path.dirname(here), "data", "orders_cn_40.csv")
    cat = load_catalog(os.path.join(here, "metrics_catalog.json"))
    conn, header, n = build_db(csv_path)
    ok, missing = available_metrics(cat, header)
    print("行数 %d｜可用指标 %s｜缺字段指标 %s" % (n, ok, missing))

    sql = render_pair_sql(cat, ["orders", "sales", "qty", "aov", "refund_rate", "new_ratio"], "2025-10")
    print("\n--- 渲染出的月报 SQL ---\n" + sql)
    cols, rows = run(conn, sql)
    print("\n--- 对齐后的指标文本 ---")
    print(metric_text(cat, cols, rows[0]))

    expect = {"订单数": (10, 17), "销售额": (10096.38, 19202.27), "总件数": (12, 21),
              "客单价": (1009.64, 1129.55), "退款率": (8.33, 28.57), "新客占比": (70.0, 41.18)}
    bad = []
    for i, c in enumerate(cols):
        name = c[2:]
        cur_ = "本期" in c
        want = expect[name][0 if cur_ else 1]
        got = rows[0][i]
        if abs(float(got) - want) > 0.011:
            bad.append("%s 期望 %s 实际 %s" % (c, want, got))
    print("\n与验收基准逐值比对：%s" % ("全部一致" if not bad else "不一致 → " + "；".join(bad)))

    print("\n--- 异动拆解（品类）---")
    sql2 = render_dim_sql(cat, cat["columns"]["category"], "sales", "2025-10")
    c2, r2 = run(conn, sql2)
    for r in r2:
        print("  %-4s 本期 %10.2f 上期 %10.2f 变化 %+10.2f" % (r[0], r[1], r[2], r[1] - r[2]))

    print("\n--- 复购率（缺 user_id）---")
    print("语义层判定：", "可算" if "repurchase_rate" in ok else "拒答 —— 缺字段 %s" % missing.get("repurchase_rate"))
