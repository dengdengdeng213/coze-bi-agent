# -*- coding: utf-8 -*-
"""企业级参考风格架构图（Pillow 手绘，1800x1200）。"""
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 1800, 1200
BOLD = "C:/Windows/Fonts/msyhbd.ttc"
REG = "C:/Windows/Fonts/msyh.ttc"

F = {
    "title": ImageFont.truetype(BOLD, 33),
    "tag": ImageFont.truetype(REG, 15),
    "sec": ImageFont.truetype(REG, 21),
    "box": ImageFont.truetype(REG, 20),
    "boxb": ImageFont.truetype(BOLD, 20),
    "small": ImageFont.truetype(REG, 15),
    "tiny": ImageFont.truetype(REG, 13),
}

RED = (166, 25, 46)
INK = (32, 32, 32)
GREY = (89, 89, 89)
BD = (64, 64, 64)
LANE = (127, 127, 127)
HEAD = (226, 239, 249)
DBF = (226, 240, 217)
WHITE = (255, 255, 255)
BLUE = (31, 78, 121)

img = Image.new("RGB", (W, H), WHITE)
d = ImageDraw.Draw(img)


def rect(x1, y1, x2, y2, fill=WHITE, outline=BD, w=2):
    d.rectangle([x1, y1, x2, y2], fill=fill, outline=outline, width=w)


def ctext(cx, cy, s, font, fill=INK):
    d.text((cx, cy), s, font=font, fill=fill, anchor="mm")


def ltext(x, y, s, font, fill=INK):
    d.text((x, y), s, font=font, fill=fill)


def arrow(pts, color=INK, w=2, head=8):
    for i in range(len(pts) - 1):
        d.line([pts[i], pts[i + 1]], fill=color, width=w)
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    if x1 == x2:  # 竖直
        dy = 1 if y2 > y1 else -1
        d.polygon([(x2, y2), (x2 - head // 2 - 2, y2 - dy * head), (x2 + head // 2 + 2, y2 - dy * head)], fill=color)
    else:         # 水平
        dx = 1 if x2 > x1 else -1
        d.polygon([(x2, y2), (x2 - dx * head, y2 - head // 2 - 2), (x2 - dx * head, y2 + head // 2 + 2)], fill=color)


def cylinder(x, y, w, h, label, sub=""):
    eh = 24
    d.ellipse([x, y, x + w, y + eh], fill=DBF, outline=BD, width=2)
    d.rectangle([x, y + eh // 2, x + w, y + h - eh // 2], fill=DBF)
    d.line([(x, y + eh // 2), (x, y + h - eh // 2)], fill=BD, width=2)
    d.line([(x + w, y + eh // 2), (x + w, y + h - eh // 2)], fill=BD, width=2)
    d.arc([x, y + h - eh, x + w, y + h], 0, 180, fill=BD, width=2)
    ctext(x + w // 2, y + h // 2 - 4, label, F["box"])
    if sub:
        ctext(x + w // 2, y + h // 2 + 18, sub, F["tiny"], GREY)


# ---------------- 标题 ----------------
d.rectangle([30, 40, 38, 92], fill=RED)
ltext(56, 44, "01  经营数据分析智能体工作流架构", F["title"])
d.text((1766, 56), "项目级实现 · 可复现", font=F["tag"], fill=GREY, anchor="ra")

# ---------------- 三个大栏 ----------------
rect(30, 112, 232, 866, WHITE, LANE, 2)
rect(262, 112, 1502, 866, WHITE, LANE, 2)
rect(1532, 112, 1772, 866, WHITE, LANE, 2)

ltext(50, 128, "依赖能力", F["sec"])
ltext(282, 128, "智能体与工作流编排", F["sec"])
ltext(1552, 128, "接入与发布", F["sec"])

# ---- 左栏：依赖能力 ----
CAPS = [("文件解析", "CSV / XLSX 双格式"), ("字段别名映射", "中英 / ERP 字段名"),
        ("清洗规则", "金额 · 日期 · 去重"), ("指标语义层", "8 指标 + 前置字段")]
y = 172
for t, s in CAPS:
    rect(50, y, 212, y + 56, WHITE)
    ctext(131, y + 20, t, F["box"])
    ctext(131, y + 42, s, F["tiny"], GREY)
    y += 76

d.line([(50, 604), (212, 604)], fill=LANE, width=1)
ltext(50, 692, "执行沙箱", F["small"], GREY)
ltext(50, 714, "仅标准库 · 无外网", F["tiny"], GREY)
ltext(50, 734, "SQL 只允许 SELECT", F["tiny"], GREY)
arrow([(232, 430), (262, 430)], GREY, 2)
d.text((240, 400), "调用", font=F["tiny"], fill=GREY, anchor="ms")

# ---- 右栏：接入与发布 ----
CHS = [("扣子应用商店", ""), ("网页 / H5 嵌入", ""), ("企微 · 飞书", ""), ("开放 API", "")]
y = 172
for t, _ in CHS:
    rect(1552, y, 1752, y + 56, WHITE)
    ctext(1652, y + 28, t, F["box"])
    y += 76

d.line([(1552, 604), (1752, 604)], fill=LANE, width=1)
ltext(1552, 664, "运行环境", F["small"], GREY)
ltext(1552, 686, "单 Agent 自主规划", F["tiny"], GREY)
ltext(1552, 706, "豆包 2.0 pro", F["tiny"], GREY)
ltext(1552, 726, "上下文 3 轮 · SP 防泄漏", F["tiny"], GREY)
ltext(1552, 760, '接入网关', F['small'], GREY)
ltext(1552, 782, 'SSO · RBAC', F['tiny'], GREY)
ltext(1552, 802, '请求与结果通道', F['tiny'], GREY)
arrow([(1502, 430), (1532, 430)], INK, 2)

# ---------------- 中栏：智能体 + 三条工作流 ----------------
rect(618, 168, 1132, 232, HEAD)
ctext(875, 190, "经营数据分析智能体（单 Agent · 自主规划）", F["boxb"])
ctext(875, 214, "意图识别 / 文件校验 / 工作流路由 / 数字来源约束", F["tiny"], GREY)

COLS = [(300, 650, 475), (700, 1050, 875), (1100, 1450, 1275)]
HEADS = ["取数问答工作流", "异动归因工作流", "经营月报工作流"]
L2 = [("生成SQL", "自由形态查询"), ("生成拆解SQL", "固定 3 列"), ("生成报表SQL", "1 行 · 指标成对")]
L4 = [("结果解读", "只用返回结果，不重算"),
      ("计算贡献度 → 归因解读", "三态 · 主因 · 反向抵消"),
      ("对齐指标 → 报表解读", "先算后舍 -20.24")]
CONTRACTS = ["contract = free", "contract = dim_cur_prev", "contract = pair_metrics"]

L1Y, L2Y, L3Y, L4Y = 300, 396, 492, 588

for i, (x1, x2, cx) in enumerate(COLS):
    rect(x1, L1Y, x2, L1Y + 56, HEAD)
    ctext(cx, L1Y + 28, HEADS[i], F["box"])

    rect(x1, L2Y, x2, L2Y + 56, WHITE)
    ctext(cx, L2Y + 20, L2[i][0], F["box"])
    ctext(cx, L2Y + 42, L2[i][1], F["tiny"], GREY)

    rect(x1, L3Y, x2, L3Y + 56, WHITE)
    ctext(cx, L3Y + 20, "安全校验 → 执行查询", F["box"])
    ctext(cx, L3Y + 42, CONTRACTS[i], F["tiny"], GREY)

    rect(x1, L4Y, x2, L4Y + 60, WHITE)
    ctext(cx, L4Y + 22, L4[i][0], F["box"])
    ctext(cx, L4Y + 44, L4[i][1], F["tiny"], GREY)

    cylinder(cx - 100, 676, 200, 150, "内存 SQLite", "user_data 单表 · 中文列名")

    arrow([(cx, L1Y + 58), (cx, L2Y - 2)])
    arrow([(cx, L2Y + 58), (cx, L3Y - 2)])
    arrow([(cx, L3Y + 58), (cx, L4Y - 2)])
    arrow([(cx, L4Y + 62), (cx, 674)], BLUE)

# 智能体 → 三条工作流
for _, _, cx in COLS:
    arrow([(cx, 270), (cx, L1Y - 2)])
d.line([(475, 270), (1275, 270)], fill=INK, width=2)
arrow([(875, 234), (875, 268)])

# 中栏底部说明
d.line([(282, 838), (1482, 838)], fill=LANE, width=1)
ctext(882, 852, "执行层（解析 / 校验 / 执行）三条工作流各一份，代码同源；SQL 仅允许 SELECT 单表 user_data",
      F["tiny"], GREY)

# ---------------- 数据与评测体系 ----------------
rect(30, 888, 1772, 1000, WHITE, LANE, 2)
ltext(50, 900, "数据与评测体系", F["sec"])
BANDS = [("上传数据（CSV / XLSX）", 50, 600), ("语义层 metrics_catalog（8 指标 + 前置字段）", 626, 1150),
         ("评测 harness（13 用例 + 1.2 万行脏表压测）", 1176, 1752)]
for i, (t, x1, x2) in enumerate(BANDS):
    rect(x1, 934, x2, 980, WHITE)
    ctext((x1 + x2) // 2, 957, t, F["small"])
    if i < len(BANDS) - 1:
        arrow([(x2 + 3, 957), (BANDS[i + 1][1] - 3, 957)], INK, 2)

# ---------------- 治理与运行保障 ----------------
rect(30, 1014, 1772, 1158, WHITE, LANE, 2)
ltext(50, 1026, "工程治理与运行保障（覆盖全部工作流）", F["sec"])
GOV = ["SQL 形态契约", "三态：正常 / 零基期 / 空月", "口径白名单与前置字段",
       "数字落地校验（待接入）", "回归 + 全链路自测"]
gx = [50, 396, 742, 1088, 1434]
gw = [322, 322, 322, 322, 322]
for i, t in enumerate(GOV):
    dash = (i == 3)
    rect(gx[i], 1068, gx[i] + gw[i], 1126, WHITE, (166, 166, 166) if dash else BD, 2)
    ctext(gx[i] + gw[i] // 2, 1097, t, F["small"], GREY if dash else INK)

# ---------------- 图例 ----------------
LG = 1178
arrow([(36, LG), (76, LG)], INK, 2)
ltext(84, LG - 9, "流程流转", F["tiny"], GREY)
arrow([(196, LG), (236, LG)], BLUE, 2)
ltext(244, LG - 9, "数据读取", F["tiny"], GREY)
cylinder(352, LG - 12, 44, 24, "", "")
ltext(406, LG - 9, "内存数据库", F["tiny"], GREY)
rect(510, LG - 8, 546, LG + 8, WHITE, (166, 166, 166), 2)
ltext(556, LG - 9, "待接入", F["tiny"], GREY)
d.text((1766, LG - 9), "版本：v2 · 对应 docs/10 装配单", font=F["tiny"], fill=GREY, anchor="ra")

out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images")
os.makedirs(out, exist_ok=True)
path = os.path.join(out, "architecture_ref.png")
img.save(path, "PNG")
print(path, os.path.getsize(path))
