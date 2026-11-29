# -*- coding: utf-8 -*-
"""重建测试文件：示例_店铺订单_40行.csv / .xlsx（与 11-21 原版逐字节同源）"""
import csv, os, random, sys
from datetime import date, timedelta

sys.stdout.reconfigure(encoding='utf-8')
random.seed(7)
d = r'C:\Users\dengdengdeng111\Desktop\扣子AI经营分析助手项目\08_测试文件'
os.makedirs(d, exist_ok=True)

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

for r in rows:
    if r[2] == '数码' and r[1] >= '2025-10-10':
        r[5] = round(r[5] * 0.45, 2)

csv_path = os.path.join(d, '示例_店铺订单_40行.csv')
with open(csv_path, 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f)
    w.writerow(['订单号', '下单日期', '品类', '渠道', '数量', '金额', '状态', '是否新客'])
    w.writerows(rows)

try:
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = '订单'
    ws.append(['订单号', '下单日期', '品类', '渠道', '数量', '金额', '状态', '是否新客'])
    for r in rows:
        ws.append(r)
    wb.save(os.path.join(d, '示例_店铺订单_40行.xlsx'))
    print('xlsx ok')
except Exception as e:
    print('xlsx skip:', e)

print('CSV:', csv_path, os.path.getsize(csv_path), 'bytes')

# ---- 基准值复算 ----
from collections import defaultdict
valid = [r for r in rows if r[6] not in ('已退款', '待付款')]
print('\n总行数:', len(rows), '有效行:', len(valid))

oct_ = [r for r in valid if r[1].startswith('2025-10')]
print('10月销售额: %.2f (%d 单)' % (sum(r[5] for r in oct_), len(oct_)))
sep = [r for r in valid if r[1].startswith('2025-09')]
print('9月销售额: %.2f (%d 单)' % (sum(r[5] for r in sep), len(sep)))

cat = defaultdict(float)
for r in valid:
    cat[r[2]] += r[5]
print('\n品类销售额排名（全量，排除退款/待付款）:')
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
