# -*- coding: utf-8 -*-
"""生成智能体架构图（Pillow，无第三方绘图库依赖）。"""
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 2400, 1900
BOLD = "C:/Windows/Fonts/msyhbd.ttc"
REG = "C:/Windows/Fonts/msyh.ttc"

F = {
    "title": ImageFont.truetype(BOLD, 50),
    "sub": ImageFont.truetype(REG, 23),
    "lane": ImageFont.truetype(BOLD, 31),
    "node": ImageFont.truetype(BOLD, 27),
    "body": ImageFont.truetype(REG, 20),
    "tag": ImageFont.truetype(BOLD, 20),
    "small": ImageFont.truetype(REG, 19),
    "box": ImageFont.truetype(BOLD, 23),
}

INK = (15, 23, 42)
MUTED = (71, 85, 105)
LINE = (148, 163, 184)

# 配色：共用执行层 / 模型层 / 差异层 / 未接入
C_BG = (248, 250, 252)
C_USER = (226, 232, 240)
C_AGENT = (219, 234, 254)
C_AGENT_L = (37, 99, 235)
C_SHARED = (220, 252, 231)
C_SHARED_L = (22, 163, 74)
C_MODEL = (254, 243, 199)
C_MODEL_L = (217, 119, 6)
C_DIFF = (237, 233, 254)
C_DIFF_L = (124, 58, 237)
C_GAP = (241, 245, 249)
C_END = (241, 245, 249)

img = Image.new("RGB", (W, H), C_BG)
d = ImageDraw.Draw(img)


def _rrect(x, y, w, h, r, fill, outline=None, width=3):
    """Pillow 8.0 没有 rounded_rectangle，用 pieslice 拼。"""
    d.rectangle([x + r, y, x + w - r, y + h], fill=fill)
    d.rectangle([x, y + r, x + w, y + h - r], fill=fill)
    corners = [(x, y, 180), (x + w - 2 * r, y, 270), (x, y + h - 2 * r, 90), (x + w - 2 * r, y + h - 2 * r, 0)]
    for cx, cy, start in corners:
        d.pieslice([cx, cy, cx + 2 * r, cy + 2 * r], start, start + 90, fill=fill)
    if outline:
        d.line([x + r, y, x + w - r, y], fill=outline, width=width)
        d.line([x + r, y + h, x + w - r, y + h], fill=outline, width=width)
        d.line([x, y + r, x, y + h - r], fill=outline, width=width)
        d.line([x + w, y + r, x + w, y + h - r], fill=outline, width=width)
        for cx, cy, start in corners:
            d.arc([cx, cy, cx + 2 * r, cy + 2 * r], start, start + 90, fill=outline, width=width)


def box(x, y, w, h, fill, outline, r=16, width=3, dash=False):
    _rrect(x, y, w, h, r, fill, (203, 213, 225) if dash else outline, 2 if dash else width)


def text(x, y, s, font, fill=INK):
    d.text((x, y), s, font=font, fill=fill)


def arrow_v(cx, y1, y2, color=LINE, width=4):
    d.line([(cx, y1), (cx, y2 - 2)], fill=color, width=width)
    d.polygon([(cx - 10, y2 - 14), (cx + 10, y2 - 14), (cx, y2)], fill=color)


def arrow_h(x1, x2, y, color=LINE, width=4):
    d.line([(x1, y), (x2 - 2, y)], fill=color, width=width)
    d.polygon([(x2 - 14, y - 10), (x2 - 14, y + 10), (x2, y)], fill=color)


# ---------------- 标题 ----------------
text(100, 44, "经营数据分析助手 · 架构图", F["title"])
text(100, 112, "扣子单 Agent 自主规划 + 3 条工作流 + 共享执行层 ｜ 23 节点（其中 9 个在三处复用）"
               " ｜ 6 份代码补丁 ｜ 13 用例回归 + 1.2 万行脏表压测", F["sub"], MUTED)

# ---------------- 用户层 ----------------
box(100, 168, 560, 78, C_USER, (148, 163, 184))
text(124, 186, "用户：上传 CSV / XLSX + 提问", F["box"])
text(124, 216, "file · question", F["body"], MUTED)

arrow_h(680, 830, 207)

box(850, 168, 700, 78, C_USER, (148, 163, 184))
text(874, 186, "工作流返回 → 智能体组织语言", F["box"])
text(874, 216, "数字只能来自工作流返回值，禁止模型自算", F["body"], MUTED)

arrow_h(1570, 1720, 207)

box(1740, 168, 560, 78, C_USER, (148, 163, 184))
text(1764, 186, "回答：结论 + 数字 + 口径", F["box"])
text(1764, 216, "不给数就说「请先上传文件」", F["body"], MUTED)

# ---------------- 智能体路由层 ----------------
box(100, 288, 2200, 186, C_AGENT, C_AGENT_L, r=20)
text(124, 306, "智能体 · 单 Agent（自主规划）｜ 豆包 2.0 pro ｜ 上下文 3 轮 ｜ SP 防泄漏开", F["lane"])
rules = [
    ("问「为什么 / 为什么跌」", "→ anomaly_diag"),
    ("要「月报 / 报表 / 经营情况」", "→ report_gen"),
    ("问「多少 / 排名 / 占比 / 哪个最好」", "→ file_query"),
    ("问表结构（几行几列、有什么字段）", "→ file_query"),
    ("没有上传文件就要数据", "→ 提示上传，不给数"),
    ("闲聊 / 与数据无关", "→ 固定兜底话术"),
]
for i, (a, b) in enumerate(rules):
    col, row = i // 3, i % 3
    x = 130 + col * 1080
    y = 352 + row * 38
    text(x, y, "• " + a, F["body"], INK)
    text(x + 545, y, b, F["body"], (30, 64, 175))

# ---------------- 泳道 ----------------
LYS = 512
LANES = [
    ("file_query", "取数问答 · 7 节点", 100),
    ("anomaly_diag", "异动归因 · 8 节点", 850),
    ("report_gen", "经营月报 · 8 节点", 1600),
]
LANE_W = 700
for name, desc, x in LANES:
    box(x, LYS, LANE_W, 56, (255, 255, 255), (203, 213, 225), r=14, width=2)
    text(x + 20, LYS + 12, name, F["lane"])
    text(x + 30 + int(d.textlength(name, font=F["lane"])), LYS + 20, desc, F["body"], MUTED)

# 节点定义：(编号, 标题, 标签, 副文本 1, 副文本 2, 类型)
T_SHARED, T_MODEL, T_DIFF = "shared", "model", "diff"
COMMON = [
    ("②", "解析文件", "D", "别名映射 · 金额/日期清洗 · 去重", "→ schema_text + data_quality", T_SHARED),
    (None, None, None, None, None, None),  # 占位：生成 SQL（各工作流不同）
    ("④", "安全校验", "A", "词法白名单 · 表名白名单 · 形态契约", "contract = {c}", T_SHARED),
    ("⑤", "执行SQL", "F", "与 D 同一套清洗 → 建中文表", "→ columns / rows_json", T_SHARED),
]

LANE_NODES = {
    "file_query": [
        COMMON[0],
        ("③", "生成SQL", "模型", "按 schema 自由生成查询", "→ sql_json", T_MODEL),
        ("④", "安全校验", "A", "白名单 + 单表 + 强制 LIMIT", "contract = free", T_SHARED),
        COMMON[3],
        ("⑥", "结果解读", "模型", "只用返回的 rows，不重算", "→ answer", T_MODEL),
        ("⑦", "结束", "—", "answer / rows_json / error", "", C_END),
    ],
    "anomaly_diag": [
        COMMON[0],
        ("③", "生成拆解SQL", "模型", "固定 3 列：维度 / 本期 / 上期", "→ sql_json", T_MODEL),
        ("④", "安全校验", "A", "白名单 + 3 列契约", "contract = dim_cur_prev", T_SHARED),
        COMMON[3],
        ("⑥", "计算贡献度", "B", "三态：正常 / 零基期 / 无数据", "→ 主因 · 贡献占比 · 反向抵消", T_DIFF),
        ("⑦", "归因解读", "模型", "只引用贡献度文本", "→ answer", T_MODEL),
        ("⑧", "结束", "—", "answer / rows_json / error", "", C_END),
    ],
    "report_gen": [
        COMMON[0],
        ("③", "生成报表SQL", "模型", "只出 1 行 · 指标成对（本期/上期）", "→ sql_json", T_MODEL),
        ("④", "安全校验", "A", "白名单 + 列成对契约", "contract = pair_metrics", T_SHARED),
        COMMON[3],
        ("⑥", "对齐指标", "E", "先算后舍：-20.24 不是 -20.3", "→ metric_text + facts_json", T_DIFF),
        ("⑦", "报表解读", "模型", "逐字照抄，禁二次舍入", "→ report", T_MODEL),
        ("⑧", "结束", "—", "report / align_ok / error", "", C_END),
    ],
}

STYLE = {
    T_SHARED: (C_SHARED, C_SHARED_L, (22, 101, 52)),
    T_MODEL: (C_MODEL, C_MODEL_L, (146, 64, 14)),
    T_DIFF: (C_DIFF, C_DIFF_L, (91, 33, 182)),
}

NODE_H, GAP = 96, 34
Y0 = 592
for name, _, x in LANES:
    nodes = LANE_NODES[name]
    cx = x + LANE_W // 2
    y = Y0
    for i, (no, title, tag, l1, l2, typ) in enumerate(nodes):
        if typ == C_END:
            fill, outline, ink = C_END, (203, 213, 225), MUTED
        else:
            fill, outline, ink = STYLE[typ]
        box(x + 20, y, LANE_W - 40, NODE_H, fill, outline, r=14, width=3)
        text(x + 44, y + 14, ("%s " % no if no else "") + title, F["node"])
        if tag and tag != "—":
            tw = d.textlength(tag, font=F["tag"]) + 22
            _rrect(x + LANE_W - 44 - tw, y + 14, tw, 30, 10, (255, 255, 255), outline, 2)
            d.text((x + LANE_W - 44 - tw + 11, y + 18), tag, font=F["tag"], fill=ink)
        text(x + 44, y + 52, l1, F["small"], (51, 65, 85))
        if l2:
            text(x + 44, y + 70, l2, F["small"], MUTED)
        if i < len(nodes) - 1:
            arrow_v(cx, y + NODE_H + 2, y + NODE_H + GAP - 2)
        y += NODE_H + GAP

# ---------------- 未接入节点（提示下一步） ----------------
GY = 1500
box(100, GY, 2200, 86, C_GAP, (203, 213, 225), r=16, width=2, dash=True)
text(124, GY + 12, "待接入（P1）：数字落地校验 C —— 回答生成后回溯每个数字，未在 facts 中出现即拦截重生成", F["box"], (51, 65, 85))
text(124, GY + 50, "现状：6 份代码补丁已就绪（A/B/C/D/E/F），C 的 7 个用例已通过，尚未挂进三条工作流", F["small"], MUTED)

# ---------------- 底部护栏 ----------------
BY = 1610
text(100, BY, "工程化护栏（不在工作流里，但决定这套东西能不能复现）", F["box"], MUTED)
cards = [
    ("语义层", "metrics/metrics_catalog.json", "8 个指标 · 表达式 · 前置字段", "schema_aliases 中英双语"),
    ("清洗规则", "D / F 内嵌同一套", "日期归一 · 千分位 · 去重", "空金额 / 负金额剔除"),
    ("评测 harness", "eval/run_eval.py", "13 用例回归（含 2 条事故复现）", "11 条线上回答逐字存档"),
    ("文档", "docs/00–10 + 装配单", "诊断 09 项（P0/P1/P2）", "6 份节点代码 + 自测入口"),
]
cw = 520
for i, (t, f1, f2, f3) in enumerate(cards):
    x = 100 + i * (cw + 33)
    box(x, BY + 38, cw, 150, (255, 255, 255), (203, 213, 225), r=14, width=2)
    text(x + 20, BY + 54, t, F["box"])
    text(x + 20, BY + 90, f1, F["small"], (30, 64, 175))
    text(x + 20, BY + 118, f2, F["small"], (51, 65, 85))
    text(x + 20, BY + 146, f3, F["small"], MUTED)

# ---------------- 图例 ----------------
LX, LY = 100, 1832
legend = [(C_SHARED, C_SHARED_L, "共享执行层（三条工作流各一份，代码同源）"),
          (C_MODEL, C_MODEL_L, "大模型节点"),
          (C_DIFF, C_DIFF_L, "工作流特有计算节点（B / E）")]
for i, (fill, outline, label) in enumerate(legend):
    x = LX + i * 720
    _rrect(x, LY + 6, 34, 28, 8, fill, outline, 3)
    text(x + 46, LY + 9, label, F["small"], MUTED)

out = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "images")
os.makedirs(out, exist_ok=True)
path = os.path.join(out, "architecture.png")
img.save(path, "PNG")
print(path, os.path.getsize(path))
