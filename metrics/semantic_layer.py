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
import re
import sqlite3
from datetime import date, timedelta


# ----------------------------- 目录 -----------------------------
def load_catalog(path=None, obj=None):
    if obj is not None:
        return obj
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def available_metrics(cat, header, mapping=None):
    """按「角色是否被映射到」判断指标能不能算，而不是按中文列名硬匹配。
    这样英文表头（OrderID / Amount）也能正确判定。"""
    mapping = mapping or map_columns(header, cat)
    ok, missing = [], {}
    for mid, m in cat["metrics"].items():
        req = m.get("required", [])
        lack = [cat["columns"].get(r, r) for r in req if r not in mapping]
        if lack:
            missing[mid] = lack
        elif m.get("expr"):
            ok.append(mid)
        else:
            missing[mid] = ["表达式不可计算"]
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


# ----------------------------- 清洗层 -----------------------------
# 现实里的表几乎不长测试数据那样：英文列名、金额带千分位和货币符号、
# 日期三种格式、订单号重复、状态枚举更全。
# 直接把这些值丢给 SQLite 的 CAST 会**静默算错**（"1,234.56" → 1.0），
# 而且不报错 —— 所以清洗必须发生在解析层，SQL 只面对规范化后的数据。
MONEY_STRIP = ("¥", "￥", "$", "元", " ", "\u00a0")


def parse_money(v):
    if v is None:
        return None
    s = str(v).strip()
    if s == "":
        return None
    neg = s.startswith("(") and s.endswith(")")
    if neg:
        s = s[1:-1]
    for ch in MONEY_STRIP:
        s = s.replace(ch, "")
    s = s.replace(",", "").replace("，", "")
    try:
        x = float(s)
    except Exception:
        return None
    return -x if neg else x


def parse_date(v):
    """把 2025/10/01、2025年10月1日、2025-10-01 统一成 ISO；识别不了返回 None。"""
    s = str(v or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})\s*[-/年]\s*(\d{1,2})\s*[-/月]\s*(\d{1,2})\s*日?$", s)
    if m:
        y, mo, d = [int(x) for x in m.groups()]
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return "%04d-%02d-%02d" % (y, mo, d)
        return None
    if re.match(r"^\d{5}$", s):          # Excel 日期序列号
        try:
            return (date(1899, 12, 30) + timedelta(days=int(s))).isoformat()
        except Exception:
            return None
    return None


def map_columns(header, cat):
    """按 catalog 里的 schema_aliases 把中/英文列名映射到标准角色。"""
    aliases = cat.get("schema_aliases") or {}
    norm = {}
    for h in header:
        norm[str(h).strip().lower()] = h
    out = {}
    for role, names in aliases.items():
        for n in names:
            if str(n).strip().lower() in norm:
                out[role] = norm[str(n).strip().lower()]
                break
    return out


def clean_table(header, rows, cat):
    """返回 (clean_rows, quality)。clean_rows 用 catalog 标准列名，值已规范化。"""
    mapping = map_columns(header, cat)
    canon = cat["columns"]
    quality = {"rows_in": len(rows), "dup_rows": 0, "empty_amount": 0, "negative_amount": 0,
               "bad_date": 0, "unknown_status": {}, "blank_new_customer": 0,
               "mapped": dict(mapping)}
    idx = {role: header.index(col) for role, col in mapping.items()}
    status_valid = set(cat["status"]["valid"])
    status_invalid = set(cat["status"]["invalid"])

    seen = set()
    out = []
    for r in rows:
        def get(role):
            i = idx.get(role)
            return r[i] if i is not None and i < len(r) else ""

        oid = str(get("order")).strip()
        d = parse_date(get("date"))
        amt = parse_money(get("amount"))
        qty = parse_money(get("qty"))
        status = str(get("status")).strip()
        newc = str(get("new_customer")).strip()

        key = (oid, d, amt)
        if oid and key in seen:            # 同一单号 + 同日期 + 同金额 = 重复录入
            quality["dup_rows"] += 1
            continue
        if oid:
            seen.add(key)

        if d is None:
            quality["bad_date"] += 1
            continue
        if amt is None:
            quality["empty_amount"] += 1
            continue
        if amt < 0:
            quality["negative_amount"] += 1     # 冲红 / 退款行，不进有效销售
            continue
        if status and status not in status_valid and status not in status_invalid:
            quality["unknown_status"][status] = quality["unknown_status"].get(status, 0) + 1

        if newc in ("Y", "y", "YES", "yes", "1"):
            newc = "是"
        elif newc in ("N", "n", "NO", "no", "0"):
            newc = "否"
        elif newc == "":
            quality["blank_new_customer"] += 1

        out.append({
            canon["order"]: oid,
            canon["date"]: d,
            canon["category"]: str(get("category")).strip(),
            canon["channel"]: str(get("channel")).strip(),
            canon["qty"]: int(qty) if qty is not None else 0,
            canon["amount"]: amt,
            canon["status"]: status,
            canon["new_customer"]: newc,
        })
    quality["rows_out"] = len(out)
    return out, quality


def build_db_from_clean(clean_rows, cat, table=None):
    table = table or cat["table"]
    cols = [cat["columns"][k] for k in
            ("order", "date", "category", "channel", "qty", "amount", "status", "new_customer")]
    conn = sqlite3.connect(":memory:")
    conn.execute('CREATE TABLE "%s" (%s)' % (table, ",".join('"%s"' % c for c in cols)))
    sql = 'INSERT INTO "%s" (%s) VALUES (%s)' % (
        table, ",".join('"%s"' % c for c in cols), ",".join("?" * len(cols)))
    conn.executemany(sql, [[r[c] for c in cols] for r in clean_rows])
    conn.commit()
    return conn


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
