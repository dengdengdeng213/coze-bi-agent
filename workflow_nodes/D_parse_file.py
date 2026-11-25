# -*- coding: utf-8 -*-
"""
补丁 D · 解析文件（替换三条工作流的「解析文件」节点）
============================================================
为什么换：
  现在的解析节点只做「下载 + 读表 + 拼 schema_text」，把用户上传的原始值原样交给 SQL。
  换一份真实数据就会静默算错 —— 本地压测（12,240 行英文脏表）结果：

      10 月销售额：真值 432,066.70，直接 CAST 得 242,324.49，少算 43.9%（不报错）
      原因：SQLite 把 "1,234.56" CAST 成 1.0，把 "¥2,345.67" CAST 成 0.0

  本版在解析层做五件事：
    1) 列名别名映射（中文 / 英文 / 常见 ERP 字段名都能认）
    2) 金额清洗：千分位、货币符号、括号负数、全角空格
    3) 日期归一：2025-10-01 / 2025/10/01 / 2025年10月1日 / Excel 序列号 → YYYY-MM-DD
    4) 整行去重（同单号 + 同日期 + 同金额）与不可用行剔除（空金额、负金额）
    5) 产出 data_quality：把「剔了什么、剔了多少」告诉解读层，而不是静默吞掉

输出变量
  schema_text(String) col_count(Number) row_count(Number) parse_ok(Boolean)
  parse_err(String) file_type(String) data_quality(String) quality_json(String)

与 metrics/semantic_layer.py 的 clean_table 是同一套规则（节点里不能 import，
所以内嵌了一份）；改口径时两边要一起改，改完跑 python scripts/selftest.py。
"""

import csv
import io
import json
import re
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

# ---------------- 口径配置（改口径只改这里） ----------------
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
MAX_SAMPLE = 12          # schema_text 里每个字段最多列几个示例值
LOW_CARDINALITY = 15     # 唯一值不超过这个数就把全部取值写进 schema


# ---------------- 读源 ----------------
def read_source(f, timeout=60):
    """f 可以是扣子的 File（dict/URL）、http(s) 地址，或本地路径（便于自测）。"""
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


# ---------------- 格式识别 ----------------
def guess_type(name, data):
    low = (name or "").lower()
    if low.endswith(".csv") or low.endswith(".txt"):
        return "csv"
    if low.endswith(".xlsx") or low.endswith(".xlsm"):
        return "xlsx"
    if low.endswith(".xls"):
        return "xls"
    if data[:2] == b"PK":          # xlsx 是 zip
        return "xlsx"
    return "csv"


# ---------------- CSV ----------------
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
    body = [r for r in rows[1:] if len(r) >= 1]
    return header, body, {"encoding": enc, "delimiter": delim}


# ---------------- XLSX ----------------
def _col_letters(ref):
    m = re.match(r"([A-Z]+)", ref or "")
    if not m:
        return 0
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def read_xlsx(data):
    """只用标准库：sharedStrings + inlineStr + 数字 + 日期序列号。"""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = z.namelist()
    shared = []
    if "xl/sharedStrings.xml" in names:
        root = ET.fromstring(z.read("xl/sharedStrings.xml"))
        for si in root:
            shared.append("".join(t.text or "" for t in si.iter() if t.tag.endswith("}t")))

    # 取第一张工作表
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
    return header, body, {"sheet": sheet_path.split("/")[-1], "sharedStrings": len(shared)}


# ---------------- 清洗 ----------------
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
        # Excel 日期序列号：1900-01-01 = 1，2020~2035 落在 43831~49674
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
               "blank_new_customer": 0, "mapped": dict(mapping), "unmapped_roles": []}
    idx = {role: header.index(col) for role, col in mapping.items()}
    for role in CANON:
        if role not in idx:
            quality["unmapped_roles"].append(CANON[role])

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


# ---------------- schema_text ----------------
def describe_type(file_type, meta):
    """给模型看的一句话，不要直接 str(dict)。"""
    if not meta:
        return file_type
    if file_type == "csv":
        return "csv（编码 %s，分隔符 %s）" % (meta.get("encoding", "?"), meta.get("delimiter", ","))
    if file_type == "xlsx":
        return "xlsx（工作表 %s）" % meta.get("sheet", "sheet1")
    return file_type


def build_schema(rows, mapping, quality, file_type, meta):
    cols = list(CANON.values())
    lines = ["表名：user_data",
             "文件类型：%s" % describe_type(file_type, meta),
             "行数：%d（原始 %d 行，清洗后有效 %d 行）"
             % (quality["rows_out"], quality["rows_in"], quality["rows_out"]),
             "", "字段："]
    for c in cols:
        vals = [r.get(c) for r in rows]
        non_empty = [v for v in vals if v not in ("", None)]
        if not non_empty:
            lines.append("- %s（空）" % c)
            continue
        uniq = []
        for v in non_empty:
            if v not in uniq:
                uniq.append(v)
        if c == CANON["date"]:
            lines.append("- %s（日期，范围 %s ~ %s）" % (c, min(non_empty), max(non_empty)))
        elif c in (CANON["amount"], CANON["qty"]):
            nums = [float(v) for v in non_empty if isinstance(v, (int, float))]
            unit = "元" if c == CANON["amount"] else "件"
            if nums:
                fmt = "%.2f" if c == CANON["amount"] else "%g"
                lines.append(("- %s（数值，范围 " + fmt + " ~ " + fmt + "，单位%s）") %
                             (c, min(nums), max(nums), unit))
            else:
                lines.append("- %s（数值）" % c)
        elif len(uniq) <= LOW_CARDINALITY:
            lines.append("- %s（文本，%d 种取值：%s）" % (c, len(uniq), " / ".join(str(u) for u in uniq)))
        else:
            lines.append("- %s（文本，唯一值 %d 个，示例：%s）"
                         % (c, len(uniq), " / ".join(str(u) for u in uniq[:MAX_SAMPLE])))

    lines += ["", "注意事项：",
              "1. 中文列名必须用双引号包裹；字段名逐字复制，不要改写。",
              "2. 日期已统一为 YYYY-MM-DD 文本，用 substr(\"%s\",1,7) = '2025-10' 判月份，"
              "不要用 MONTH()/YEAR()。" % CANON["date"],
              "3. 有效订单 = 状态 IN (%s)；退款率分母用当期全部订单。" % ",".join("'%s'" % s for s in VALID_STATUS),
              "4. 结果只用 SELECT，单表 user_data，带 LIMIT 1000。"]
    if quality["unmapped_roles"]:
        lines.append("5. 缺失字段：%s —— 依赖这些字段的指标不要计算。"
                     % "、".join(quality["unmapped_roles"]))
    return "\n".join(lines)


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
    if q["unknown_status"]:
        parts.append("未登记状态 %s" % json.dumps(q["unknown_status"], ensure_ascii=False))
    if q["blank_new_customer"]:
        parts.append("新客标识为空 %d" % q["blank_new_customer"])
    head = "原始 %d 行，有效 %d 行" % (q["rows_in"], q["rows_out"])
    return head + ("；剔除：" + "、".join(parts) if parts else "；未发现脏数据")


# ---------------- 节点入口 ----------------
async def main(args: Args) -> Output:
    p = args.params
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
            raise ValueError("清洗后没有可用行（原始 %d 行），请检查是否有日期列、金额列"
                             % q["rows_in"])

        schema = build_schema(rows, mapping, q, ftype, meta)
        return {
            "schema_text": schema,
            "col_count": len(header),
            "row_count": len(rows),
            "parse_ok": True,
            "parse_err": "",
            "file_type": ftype,
            "data_quality": quality_text(q),
            "quality_json": json.dumps(q, ensure_ascii=False),
        }
    except Exception as e:
        return {
            "schema_text": "", "col_count": 0, "row_count": 0, "parse_ok": False,
            "parse_err": str(e)[:300], "file_type": "",
            "data_quality": "", "quality_json": "{}",
        }


# ---------------- 本地自测 ----------------
if __name__ == "__main__":
    import asyncio
    import os
    import sys

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    cases = [
        ("中文干净表（40 行）", os.path.join(root, "data", "orders_cn_40.csv")),
        ("中文 xlsx（inlineStr）", os.path.join(root, "data", "orders_cn_40.xlsx")),
        ("英文脏表（12,240 行）", os.path.join(root, "data", "orders_en_dirty.csv")),
    ]

    class A:
        def __init__(self, params):
            self.params = params

    ok = 0
    for label, path in cases:
        if not os.path.exists(path):
            print("[SKIP] %s" % label)
            continue
        r = asyncio.get_event_loop().run_until_complete(main(A({"file": path})))
        good = r["parse_ok"] and r["row_count"] > 0
        ok += good
        print("[%s] %-22s 行=%d 列=%d 类型=%s" % ("PASS" if good else "FAIL", label,
                                                 r["row_count"], r["col_count"], r["file_type"]))
        print("       质量：%s" % r["data_quality"])
        if not good:
            print("       错误：%s" % r["parse_err"])
    print("\n自测：%d/%d 通过" % (ok, len(cases)))
    sys.exit(0 if ok == len(cases) else 1)
