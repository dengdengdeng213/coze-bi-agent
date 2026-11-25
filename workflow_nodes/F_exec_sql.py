# -*- coding: utf-8 -*-
"""
补丁 F · 执行SQL（替换三条工作流的「执行SQL」节点）
============================================================
为什么必须换：
  执行SQL 是独立代码节点 —— 它自己重新下载文件、自己建表。
  如果只有「解析文件」换成 D 版，解析层会说「表里有 订单号/下单日期/金额」，
  而执行层建的表还是原始的 `OrderID / OrderDate / Amount`，
  于是 SQL 里的 "订单号" 查不到 → no such column。

  换句话说：**解析层与执行层必须是同一张表**。D 负责清洗并描述 schema，
  F 负责用同一套清洗规则建表并执行 —— 函数逐字复制自 D_parse_file.py，
  改一处要改两处（本地自测会自动比对两边的行数，防止悄悄分叉）。

性能说明（诚实写在这里）：
  扣子代码节点之间不能传数据库连接，所以这个节点会**再下载一次文件**。
  现有系统本来就是这样（月报 133 秒的原因之一）。
  后续优化：解析节点输出 clean_rows_json，执行节点优先用它，省掉第二次下载
  （见 docs/09 的 P2-3），但要注意扣子节点变量大小限制。

扣子节点配置
  输入：file(File) ← 开始 / file
        sql(String) ← 安全校验 / sql
  输出：columns(String) rows_json(String) row_count(Number) error(String)
        preview_rows(String) data_quality(String)
"""

import csv
import io
import json
import re
import sqlite3
import urllib.request
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree as ET

try:  # 扣子运行时注入；本地自测兜底
    Args  # noqa
    Output  # noqa
except NameError:
    class Args(object):
        params = {}

    Output = dict

MAX_ROWS = 1000

# ---------------- 口径配置（必须与 D_parse_file.py 保持一致） ----------------
CANON = {
    "order": "订单号", "date": "下单日期", "amount": "金额", "qty": "数量",
    "status": "状态", "category": "品类", "channel": "渠道", "new_customer": "是否新客",
}
ALIASES = {
    "order": ["订单号", "OrderID", "order_id", "订单编号", "InvoiceNo", "invoice_no", "订单"],
    "date": ["下单日期", "OrderDate", "order_date", "订单日期", "InvoiceDate", "日期", "付款时间"],
    "amount": ["金额", "Amount", "amount", "订单金额", "实付金额", "UnitPrice", "销售额", "GMV"],
    "qty": ["数量", "Qty", "qty", "quantity", "Quantity", "件数", "购买数量"],
    "status": ["状态", "Status", "status", "订单状态"],
    "category": ["品类", "Category", "category", "商品类别", "类目", "分类"],
    "channel": ["渠道", "Channel", "channel", "销售渠道", "来源"],
    "new_customer": ["是否新客", "IsNewCustomer", "is_new_customer", "新客", "是否新用户", "is_new"],
}
VALID_STATUS = ("已付款", "已完成")
INVALID_STATUS = ("已退款", "待付款", "已取消", "售后中", "退款中", "交易关闭")


# ---------------- 读源 ----------------
def read_source(f, timeout=60):
    url, name = "", ""
    if isinstance(f, dict):
        url = f.get("url") or f.get("file_url") or f.get("link") or ""
        name = f.get("name") or f.get("file_name") or ""
    else:
        s = str(f or "").strip()
        if s.startswith("{"):
            try:
                o = json.loads(s)
                url = o.get("url") or o.get("file_url") or ""
                name = o.get("name") or ""
            except Exception:
                url = s
        else:
            url = s
    if not url:
        raise ValueError("没有拿到文件地址")
    if url.startswith("http://") or url.startswith("https://"):
        req = urllib.request.Request(url, headers={"User-Agent": "coze-bi-agent/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    else:
        with open(url.replace("file:///", ""), "rb") as fh:
            data = fh.read()
    if not name:
        name = url.split("?")[0].rstrip("/").split("/")[-1]
    return data, name


def guess_type(name, data):
    low = (name or "").lower()
    if low.endswith(".csv") or low.endswith(".txt"):
        return "csv"
    if low.endswith(".xlsx") or low.endswith(".xlsm"):
        return "xlsx"
    if low.endswith(".xls"):
        return "xls"
    if data[:2] == b"PK":
        return "xlsx"
    return "csv"


def sniff_delimiter(text):
    head = "\n".join(text.splitlines()[:5])
    counts = {d: head.count(d) for d in (",", "\t", ";", "|")}
    best = max(counts, key=counts.get)
    return best if counts[best] > 0 else ","


def decode_bytes(data):
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk", "latin-1"):
        try:
            return data.decode(enc), enc
        except Exception:
            continue
    return data.decode("utf-8", "replace"), "utf-8(replace)"


def read_csv(data):
    text, enc = decode_bytes(data)
    delim = sniff_delimiter(text)
    rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise ValueError("CSV 是空的")
    header = [str(h).strip() for h in rows[0]]
    body = rows[1:]
    return header, body, {"encoding": enc, "delimiter": delim}


def _col_letters(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    if not m:
        return 0
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(data):
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root:
            shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))
    sheet_paths = sorted([n for n in names if n.startswith("xl/worksheets/sheet")])
    if not sheet_paths:
        raise ValueError("xlsx 里没有工作表")
    sheet_path = sheet_paths[0]
    root = ET.fromstring(z.read(sheet_path))
    rows = []
    for row in root.iter():
        if not row.tag.endswith("}row"):
            continue
        cells = {}
        for c in row:
            if not c.tag.endswith("}c"):
                continue
            idx = _col_letters(c.get("r"))
            t = c.get("t")
            val = None
            if t == "inlineStr":
                val = "".join(x.text or "" for x in c.iter() if x.tag.endswith("}t"))
            elif t == "s":
                v = c.find(".//{*}v")
                if v is not None and v.text is not None:
                    try:
                        val = shared[int(v.text)]
                    except Exception:
                        val = ""
            elif t == "str":
                v = c.find(".//{*}v")
                val = v.text if v is not None else ""
            else:
                v = c.find(".//{*}v")
                val = v.text if v is not None else None
            cells[idx] = val
        if cells:
            width = max(cells) + 1
            rows.append([cells.get(i, "") for i in range(width)])
    rows = [r for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        raise ValueError("工作表是空的")
    header = [str(h).strip() for h in rows[0]]
    body = [[("" if c is None else str(c)) for c in r] for r in rows[1:]]
    return header, body, {"sheet": sheet_path.split("/")[-1]}


# ---------------- 清洗（与 D 同源） ----------------
MONEY_STRIP = ("¥", "￥", "$", "元", " ", "\u00a0", "RMB")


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
        return -float(s) if neg else float(s)
    except Exception:
        return None


def parse_date(v, assume_date_col=False):
    s = str(v or "").strip()
    if not s:
        return None
    m = re.match(r"^(\d{4})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})\s*日?$", s)
    if m:
        y, mo, d = [int(x) for x in m.groups()]
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return "%04d-%02d-%02d" % (y, mo, d)
        return None
    if re.match(r"^\d+(\.0+)?$", s):
        n = float(s)
        if assume_date_col and 20000 <= n <= 60000:
            try:
                return (date(1899, 12, 30) + timedelta(days=int(n))).isoformat()
            except Exception:
                return None
    return None


def map_columns(header):
    norm = {}
    for h in header:
        norm[str(h).strip().lower()] = h
    out = {}
    for role, names in ALIASES.items():
        for n in names:
            if str(n).strip().lower() in norm:
                out[role] = norm[str(n).strip().lower()]
                break
    return out


def clean(header, body, mapping):
    quality = {"rows_in": len(body), "dup_rows": 0, "empty_amount": 0,
               "negative_amount": 0, "bad_date": 0, "unknown_status": {},
               "blank_new_customer": 0}
    idx = {role: header.index(col) for role, col in mapping.items()}

    date_is_text = True
    if "date" in idx:
        sample = [str(r[idx["date"]]).strip() for r in body[:20] if idx["date"] < len(r)]
        date_is_text = any(re.search(r"[-/年月]", s or "") for s in sample)

    seen = set()
    out = []
    for r in body:
        def get(role):
            i = idx.get(role)
            return r[i] if i is not None and i < len(r) else ""

        oid = str(get("order")).strip()
        d = parse_date(get("date"), assume_date_col=not date_is_text)
        amt = parse_money(get("amount"))
        qty = parse_money(get("qty"))
        status = str(get("status")).strip()
        newc = str(get("new_customer")).strip()

        key = (oid, d, amt)
        if oid and key in seen:
            quality["dup_rows"] += 1
            continue
        if oid:
            seen.add(key)
        if "date" in idx and d is None:
            quality["bad_date"] += 1
            continue
        if "amount" in idx and amt is None:
            quality["empty_amount"] += 1
            continue
        if amt is not None and amt < 0:
            quality["negative_amount"] += 1
            continue
        if status and status not in VALID_STATUS and status not in INVALID_STATUS:
            quality["unknown_status"][status] = quality["unknown_status"].get(status, 0) + 1
        if newc in ("Y", "y", "YES", "yes", "1", "true", "TRUE"):
            newc = "是"
        elif newc in ("N", "n", "NO", "no", "0", "false", "FALSE"):
            newc = "否"
        elif newc == "":
            quality["blank_new_customer"] += 1

        out.append({
            CANON["order"]: oid,
            CANON["date"]: d or "",
            CANON["category"]: str(get("category")).strip(),
            CANON["channel"]: str(get("channel")).strip(),
            CANON["qty"]: int(qty) if qty is not None else 0,
            CANON["amount"]: round(amt, 2) if amt is not None else None,
            CANON["status"]: status,
            CANON["new_customer"]: newc,
        })
    quality["rows_out"] = len(out)
    return out, quality


def build_db(rows, table="user_data"):
    """建「中文标准列名」的表 —— 这是与解析层 schema 对齐的关键。"""
    cols = [CANON[k] for k in ("order", "date", "category", "channel", "qty", "amount", "status", "new_customer")]
    conn = sqlite3.connect(":memory:")
    conn.execute('CREATE TABLE "%s" (%s)' % (table, ",".join('"%s"' % c for c in cols)))
    sql = 'INSERT INTO "%s" (%s) VALUES (%s)' % (
        table, ",".join('"%s"' % c for c in cols), ",".join("?" * len(cols)))
    conn.executemany(sql, [[r[c] for c in cols] for r in rows])
    conn.commit()
    return conn


def quality_text(q):
    parts = []
    if q["dup_rows"]:
        parts.append("重复行 %d" % q["dup_rows"])
    if q["empty_amount"]:
        parts.append("金额为空 %d" % q["empty_amount"])
    if q["negative_amount"]:
        parts.append("负金额 %d（按退款/冲红剔除）" % q["negative_amount"])
    if q["bad_date"]:
        parts.append("日期无法解析 %d" % q["bad_date"])
    if q.get("unknown_status"):
        parts.append("未登记状态 %s" % json.dumps(q["unknown_status"], ensure_ascii=False))
    head = "原始 %d 行，有效 %d 行" % (q["rows_in"], q["rows_out"])
    return head + ("；剔除：" + "、".join(parts) if parts else "；未发现脏数据")


# ---------------- 节点入口 ----------------
async def main(args: Args) -> Output:
    p = args.params
    sql = str(p.get("sql") or "").strip()
    empty = {"columns": "", "rows_json": "[]", "row_count": 0,
             "preview_rows": "", "data_quality": ""}

    if not sql:
        out = dict(empty)
        out["error"] = "SQL 为空"
        return out
    if not re.match(r"(?is)^\s*select\b", sql):
        out = dict(empty)
        out["error"] = "只允许 SELECT 语句（当前：%s）" % sql[:40]
        return out

    try:
        data, name = read_source(p.get("file"))
        ftype = guess_type(name, data)
        if ftype == "xlsx":
            header, body, meta = read_xlsx(data)
        elif ftype == "xls":
            raise ValueError("暂不支持 .xls（老格式二进制），请另存为 .xlsx 或 .csv")
        else:
            header, body, meta = read_csv(data)

        mapping = map_columns(header)
        rows, q = clean(header, body, mapping)
        if not rows:
            out = dict(empty)
            out["error"] = "清洗后没有可用行（原始 %d 行）" % q["rows_in"]
            out["data_quality"] = quality_text(q)
            return out

        conn = build_db(rows)
        cur = conn.execute(sql)
        cols = [d[0] for d in cur.description or []]
        data_rows = [list(r) for r in cur.fetchall()]

        # 浮点尾巴（19202.269999999997）只影响展示，不影响结论：
        # 解读层用的是对齐后的 metric_text。这里顺手收敛到 6 位，避免下游直接渲染时难看。
        data_rows = [[round(v, 6) if isinstance(v, float) else v for v in r] for r in data_rows]

        truncated = False
        if len(data_rows) > MAX_ROWS:
            data_rows = data_rows[:MAX_ROWS]
            truncated = True

        preview = "\n".join(
            " | ".join("" if v is None else str(v) for v in r) for r in data_rows[:3]
        )
        return {
            "columns": ",".join(cols),
            "rows_json": json.dumps(data_rows, ensure_ascii=False),
            "row_count": len(data_rows),
            "error": ("结果超过 %d 行，已截断——请让用户改成聚合查询" % MAX_ROWS) if truncated else "",
            "preview_rows": preview,
            "data_quality": quality_text(q),
        }
    except Exception as e:
        out = dict(empty)
        out["error"] = str(e)[:300]
        return out


# ---------------- 本地自测 ----------------
if __name__ == "__main__":
    import asyncio
    import os
    import sys

    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import D_parse_file as D  # 用于比对两边清洗结果是否一致

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    class A:
        def __init__(self, params):
            self.params = params

    SQL_JAN = ('SELECT ROUND(SUM(CASE WHEN substr("下单日期",1,7)=\'2025-10\' '
               'AND "状态" IN (\'已付款\',\'已完成\') THEN "金额" END),2) AS 销售额 FROM user_data LIMIT 1000')
    SQL_CN = ('SELECT "品类" AS 维度, ROUND(SUM(CAST("金额" AS REAL)),2) AS 销售额 FROM user_data '
              'WHERE "状态" IN (\'已付款\',\'已完成\') GROUP BY "品类" ORDER BY 销售额 DESC LIMIT 1000')

    cases = [
        ("中文40行 · 品类排名", "data/orders_cn_40.csv", SQL_CN, 13470.37, 1),
        ("英文脏表 · 10月销售额", "data/orders_en_dirty.csv", SQL_JAN, 432066.70, 0),
        ("中文xlsx · 品类排名", "data/orders_cn_40.xlsx", SQL_CN, 13470.37, 1),
    ]

    ok = 0
    for label, rel, sql, expect, col in cases:
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            print("[SKIP] %s" % label)
            continue
        r = asyncio.get_event_loop().run_until_complete(
            main(A({"file": path, "sql": sql})))
        got = None
        try:
            got = float(json.loads(r["rows_json"])[0][col])
        except Exception:
            got = None
        good = r["error"] == "" and got is not None and abs(got - expect) <= 0.05
        ok += good
        print("[%s] %-24s rows=%-5d 值=%s 质量=%s"
              % ("PASS" if good else "FAIL", label, r["row_count"],
                 ("%.2f" % got) if got is not None else "—", r["data_quality"]))
        if not good:
            print("        error=%s" % r["error"])

    # 与 D 的一致性：同一文件，F 清洗后的有效行数必须等于 D 的 row_count
    for rel in ("data/orders_cn_40.csv", "data/orders_en_dirty.csv"):
        path = os.path.join(root, rel)
        if not os.path.exists(path):
            continue
        rd = asyncio.get_event_loop().run_until_complete(D.main(A({"file": path})))
        rf = asyncio.get_event_loop().run_until_complete(main(A({"file": path, "sql": SQL_JAN})))
        m = re.search(r"有效 (\d+) 行", rf.get("data_quality") or "")
        rows_f = int(m.group(1)) if m else -1
        same = rd["row_count"] == rows_f
        print("[%s] 与 D 一致：%s → D=%d / F=%d"
              % ("PASS" if same else "FAIL", rel.split("/")[-1], rd["row_count"], rows_f))
        ok += same

    # 两条防护
    r1 = asyncio.get_event_loop().run_until_complete(main(A({"file": "", "sql": ""})))
    print("[%s] 空 SQL：error=%s" % ("PASS" if r1["error"] else "FAIL", r1["error"]))
    ok += bool(r1["error"])
    r2 = asyncio.get_event_loop().run_until_complete(
        main(A({"file": os.path.join(root, "data/orders_cn_40.csv"), "sql": "DROP TABLE user_data"})))
    print("[%s] 非 SELECT：error=%s" % ("PASS" if r2["error"] else "FAIL", r2["error"]))
    ok += bool(r2["error"])

    total = len(cases) + 2 + 2
    print("\n自测：%d/%d 通过" % (ok, total))
    sys.exit(0 if ok == total else 1)
