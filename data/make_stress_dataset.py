# -*- coding: utf-8 -*-
"""
生成「压力测试数据」：英文列名 + 脏数据 + 1.2 万行
============================================================
用途：验证「换一份真实数据还准吗」。不是业务数据，是**对抗数据**。

它故意制造真实世界最常见的 7 类脏法：
  1. 列名是英文（OrderID / Amount / OrderDate…），不是中文
  2. 金额带千分位和货币符号（"1,234.56"、"¥2,345.67"），直接 CAST 会静默截断
  3. 金额为空、为负数（退款行）
  4. 日期三种格式混排（2025-10-01 / 2025/10/01 / 2025年10月1日）
  5. 订单号重复（同一单分多行，扫码/POS 常见）
  6. 状态枚举更全（已付款 / 已完成 / 已退款 / 待付款 / 已取消 / 售后中）
  7. 是否新客列混用 是/否/Y/N/空

生成逻辑：先造「干净真值」，再按比例弄脏并写出 CSV。
真值单独存 truth.json，供 robustness 测试比对 —— 这样能分清「清洗错了」和「SQL 算错了」。

用法
    python data/make_stress_dataset.py
"""

import csv
import json
import os
import random
from collections import defaultdict
from datetime import date, timedelta

OUT = os.path.dirname(os.path.abspath(__file__))
random.seed(20261125)

N = 12000
HEADER = ["OrderID", "OrderDate", "Category", "Channel", "Qty", "Amount", "Status", "IsNewCustomer"]
CATS = ["数码", "家电", "服饰", "美妆", "食品", "家居"]
CHANS = ["抖音", "天猫", "京东", "小程序", "APP"]
STATUS = ["已付款", "已完成", "已付款", "已完成", "已退款", "待付款", "已取消", "售后中"]
VALID = ("已付款", "已完成")

start = date(2025, 1, 1)
clean_rows = []
for i in range(1, N + 1):
    cat = random.choice(CATS)
    base = {"数码": 1800, "家电": 2600, "服饰": 320, "美妆": 380, "食品": 89, "家居": 460}[cat]
    qty = random.choices([1, 2, 3], [82, 14, 4])[0]
    amt = round(base * random.uniform(0.7, 1.1) * qty, 2)
    d = start + timedelta(days=random.randint(0, 364))
    clean_rows.append({
        "OrderID": "ORD%06d" % i,
        "OrderDate": d.isoformat(),
        "Category": cat,
        "Channel": random.choice(CHANS),
        "Qty": qty,
        "Amount": amt,
        "Status": random.choice(STATUS),
        "IsNewCustomer": random.choice(["是", "否"]) if random.random() > 0.05 else "",
    })

# 10 月人为下滑（数码），让归因有东西可讲（比例与基线数据不同，避免背答案）
for r in clean_rows:
    if r["Category"] == "数码" and r["OrderDate"] >= "2025-10-15":
        r["Amount"] = round(r["Amount"] * 0.6, 2)

# ---------- 弄脏 ----------
def dirty_date(iso):
    y, m, d = iso.split("-")
    r = random.random()
    if r < 0.18:
        return "%s/%s/%s" % (y, m, d)
    if r < 0.30:
        return "%s年%s月%s日" % (y, int(m), int(d))
    return iso


def dirty_amount(v):
    r = random.random()
    if r < 0.12:
        return "{:,.2f}".format(v)              # 千分位
    if r < 0.20:
        return "¥{:,.2f}".format(v)             # 货币符号 + 千分位
    if r < 0.23:
        return ""                                # 空值
    if r < 0.26:
        return str(-v)                           # 负行（退款/冲红）
    return "%.2f" % v


def dirty_status(s):
    return s


out_rows = []
for r in clean_rows:
    row = [
        r["OrderID"],
        dirty_date(r["OrderDate"]),
        r["Category"],
        r["Channel"],
        "" if random.random() < 0.01 else r["Qty"],
        dirty_amount(r["Amount"]),
        dirty_status(r["Status"]),
        {"是": "Y", "否": "N", "": ""}[r["IsNewCustomer"]] if random.random() < 0.15 else r["IsNewCustomer"],
    ]
    out_rows.append(row)

# 2% 订单拆成两行（同单号重复），金额各占一半 —— 用来验证「订单数要不要去重」
dup_pool = random.sample(out_rows, int(N * 0.02))
for row in dup_pool:
    out_rows.append([row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7]])

random.shuffle(out_rows)

csv_path = os.path.join(OUT, "orders_en_dirty.csv")
with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(HEADER)
    w.writerows(out_rows)

# ---------- 真值：从「写出的脏数据」反解 ----------
# 关键：真值不能在弄脏之前算，否则把「被弄丢的信息」也当成应该算进来的。
# 金额为空的行是不可恢复的数据丢失 —— 正确做法是丢弃并**报告**，不是当成 0。
def ref_money(v):
    s = str(v or "").strip()
    if s == "":
        return None
    s = s.replace("¥", "").replace("￥", "").replace(",", "")
    try:
        return float(s)
    except Exception:
        return None


def ref_date(v):
    s = str(v or "").strip().replace("年", "-").replace("月", "-").replace("日", "").replace("/", "-")
    parts = [p for p in s.split("-") if p]
    if len(parts) != 3:
        return None
    try:
        y, m, d = [int(x) for x in parts]
    except Exception:
        return None
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return None
    return "%04d-%02d-%02d" % (y, m, d)


seen = set()
usable = []
dup_n = empty_n = neg_n = baddate_n = 0
for oid, dt, cate, ch, qty, amt, st, nc in out_rows:
    d = ref_date(dt)
    a = ref_money(amt)
    key = (oid, d, a)
    if oid and key in seen:
        dup_n += 1
        continue
    if oid:
        seen.add(key)
    if d is None:
        baddate_n += 1
        continue
    if a is None:
        empty_n += 1
        continue
    if a < 0:
        neg_n += 1
        continue
    usable.append({"order": oid, "date": d, "amount": a, "status": st,
                   "category": cate, "channel": ch})

oct_all = [r for r in usable if r["date"].startswith("2025-10")]
oct_valid = [r for r in oct_all if r["status"] in VALID]
sep_valid = [r for r in usable if r["date"].startswith("2025-09") and r["status"] in VALID]

truth = {
    "rows_in_file": len(out_rows),
    "rows_usable": len(usable),
    "dup_rows": dup_n,
    "empty_amount": empty_n,
    "negative_amount": neg_n,
    "bad_date": baddate_n,
    "valid_orders": len([r for r in usable if r["status"] in VALID]),
    "oct_sales": round(sum(r["amount"] for r in oct_valid), 2),
    "oct_orders": len(oct_valid),
    "sep_sales": round(sum(r["amount"] for r in sep_valid), 2),
    "oct_refund_rate": round(100.0 * len([r for r in oct_all if r["status"] == "已退款"]) / len(oct_all), 2) if oct_all else 0,
    "category_rank": sorted(
        [(c, round(sum(r["amount"] for r in usable if r["status"] in VALID and r["category"] == c), 2))
         for c in CATS], key=lambda x: -x[1]),
    "oct_by_channel": sorted(
        [(c, round(sum(r["amount"] for r in oct_valid if r["channel"] == c), 2)) for c in CHANS],
        key=lambda x: -x[1]),
}

with open(os.path.join(OUT, "orders_en_dirty.truth.json"), "w", encoding="utf-8") as f:
    json.dump(truth, f, ensure_ascii=False, indent=2)

print("写出：", csv_path)
print("行数：%d（含重复 %d 行）" % (len(out_rows), dup_n))
print("不可恢复：金额为空 %d 行、负金额 %d 行、日期无法解析 %d 行" % (empty_n, neg_n, baddate_n))
print("真值（从脏数据正确解析后）：")
print("  可用行 %d ｜有效订单 %d ｜10 月销售额 %.2f ｜10 月订单 %d ｜9 月销售额 %.2f"
      % (len(usable), truth["valid_orders"], truth["oct_sales"], truth["oct_orders"], truth["sep_sales"]))
print("  品类第一：%s %.2f" % (truth["category_rank"][0][0], truth["category_rank"][0][1]))
print("  10 月退款率 %.2f%%" % truth["oct_refund_rate"])
