# -*- coding: utf-8 -*-
"""
重建基线数据（orders_cn_40.csv / .xlsx）
============================================================
⚠️ 这是「人造数据」，不是业务数据。
    用途只有一个：作为可复现的回归基线（random.seed(7)，任何人都能重算出同一份）。
    它的结论不能用来证明业务规律 —— 因为规律是它自己造出来的：
    下面那段「数码 × 0.45」就是「10 月数码下滑 47%」这个结论的真正来源。

    换真实数据后，本文件降级为「基线生成器」，不要在任何对外材料里
    用它支撑「我们发现数码下滑」这种判断。

用法
    python data/rebuild_baseline.py     # 生成 csv + xlsx，并打印复算基准
"""

import csv
import os
import random
import sys
from datetime import date, timedelta

OUT_DIR = os.path.dirname(os.path.abspath(__file__))
random.seed(7)

cats = [('数码', 1800), ('家电', 2600), ('服饰', 320), ('美妆', 380), ('食品', 89), ('家居', 460)]
chans = ['抖音', '天猫', '京东', '小程序', 'APP']
status = ['已完成', '已完成', '已完成', '已退款', '已付款', '待付款']
rows = []
start = date(2025, 9, 1)
for i in range(1, 41):
    c, p = random.choice(cats)
    qty = random.choices([1, 2, 3], [82, 14, 4])[0]
    amt = round(p * random.uniform(0.75, 1.0) * qty, 2)
    day = start + timedelta(days=random.randint(0, 45))
    rows.append([f'SO2025{i:04d}', day.isoformat(), c, random.choice(chans), qty, amt,
                 random.choice(status), random.choice(['是', '否'])])

# ↓↓↓ 这一行制造了「10 月数码下滑」这个结论 ↓↓↓
for r in rows:
    if r[2] == '数码' and r[1] >= '2025-10-10':
        r[5] = round(r[5] * 0.45, 2)

header = ['订单号', '下单日期', '品类', '渠道', '数量', '金额', '状态', '是否新客']
csv_path = os.path.join(OUT_DIR, 'orders_cn_40.csv')

# --check：只复算、不写文件。自测/CI 用这个模式，避免每次跑完都把 xlsx 改脏。
CHECK_ONLY = "--check" in sys.argv
if CHECK_ONLY:
    print("check-only 模式：跳过写文件，只复算基准")
else:
    with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)

    try:
        from openpyxl import Workbook          # 可选依赖，仅本地生成 xlsx 用
        wb = Workbook()
        ws = wb.active
        ws.title = '订单'
        ws.append(header)
        for r in rows:
            ws.append(r)
        wb.save(os.path.join(OUT_DIR, 'orders_cn_40.xlsx'))
        print('xlsx ok')
    except Exception as e:                      # 评测环境不装 openpyxl 也能跑
        print('xlsx skip:', e)

    print('CSV:', csv_path, os.path.getsize(csv_path), 'bytes')

# ---------------- 基准值复算 ----------------
from collections import defaultdict

valid = [r for r in rows if r[6] not in ('已退款', '待付款')]
print('\n总行数:', len(rows), '有效行:', len(valid))

oct_ = [r for r in valid if r[1].startswith('2025-10')]
sep = [r for r in valid if r[1].startswith('2025-09')]
print('10月销售额: %.2f (%d 单)' % (sum(r[5] for r in oct_), len(oct_)))
print('9月销售额 : %.2f (%d 单)' % (sum(r[5] for r in sep), len(sep)))

cat = defaultdict(float)
for r in valid:
    cat[r[2]] += r[5]
print('\n品类销售额排名（全周期，排除退款/待付款）:')
for k, v in sorted(cat.items(), key=lambda x: -x[1]):
    print('  %-4s %10.2f' % (k, v))

cur, prev = defaultdict(float), defaultdict(float)
for r in valid:
    if r[1].startswith('2025-10'):
        cur[r[2]] += r[5]
    elif r[1].startswith('2025-09'):
        prev[r[2]] += r[5]
tc, tp = sum(cur.values()), sum(prev.values())
print('\n环比: %.2f -> %.2f = %+.2f (%.2f%%)' % (tp, tc, tc - tp, (tc - tp) / tp * 100))
print('贡献度:')
for k in sorted(set(list(cur) + list(prev)), key=lambda x: cur[x] - prev[x]):
    d_ = cur[k] - prev[k]
    print('  %-4s %10.2f -> %10.2f  %+10.2f  %.1f%%' % (k, prev[k], cur[k], d_, d_ / (tc - tp) * 100))

# 兜底：与验收基准不一致就大声报错，防止「悄悄换数据」
EXPECT = {'10月销售额': (10096.38, 10), '9月销售额': (19202.27, 17)}
got = {'10月销售额': (round(sum(r[5] for r in oct_), 2), len(oct_)),
       '9月销售额': (round(sum(r[5] for r in sep), 2), len(sep))}
bad = [k for k in EXPECT if abs(got[k][0] - EXPECT[k][0]) > 0.01 or got[k][1] != EXPECT[k][1]]
print('\n基线自检：', '一致' if not bad else '不一致 → %s' % bad)
sys.exit(0 if not bad else 1)
