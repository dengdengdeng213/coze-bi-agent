# -*- coding: utf-8 -*-
"""把项目说明生成 Word 版（A4 / 微软雅黑 / 含架构图与表格）。"""
import os

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))          # 01_项目源码
PROJ = os.path.dirname(ROOT)                                               # coze-项目智能体
IMG = os.path.join(ROOT, "docs", "images", "architecture_ref.png")
OUT = os.path.join(PROJ, "经营数据分析智能体_说明文档.docx")

DARK = RGBColor(0x1F, 0x2A, 0x44)
BLUE = RGBColor(0x1F, 0x4E, 0x79)
GREY = RGBColor(0x59, 0x59, 0x59)

doc = Document()
sec = doc.sections[0]
sec.page_width, sec.page_height = Cm(21), Cm(29.7)
for side in ("left_margin", "right_margin"):
    setattr(sec, side, Cm(2.2))
sec.top_margin = Cm(2.0)
sec.bottom_margin = Cm(2.0)

style = doc.styles["Normal"]
style.font.name = "微软雅黑"
style.font.size = Pt(10.5)
style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
style.paragraph_format.line_spacing = 1.45
style.paragraph_format.space_after = Pt(4)


def h(text, level=1):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(14 if level == 1 else 10)
    p.paragraph_format.space_after = Pt(6)
    r = p.add_run(text)
    r.font.name = "微软雅黑"
    r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    r.bold = True
    r.font.size = Pt(15 if level == 1 else 12)
    r.font.color.rgb = DARK if level == 1 else BLUE
    if level == 1:
        pPr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        bottom.set(qn("w:val"), "single")
        bottom.set(qn("w:sz"), "8")
        bottom.set(qn("w:color"), "1F4E79")
        bdr.append(bottom)
        pPr.append(bdr)
    return p


def para(text, indent=0, bold=False, size=10.5, color=None):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(indent)
    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    if color:
        r.font.color.rgb = color
    return p


def bullet(text):
    p = doc.add_paragraph(text, style="List Bullet")
    p.paragraph_format.space_after = Pt(2)
    for r in p.runs:
        r.font.size = Pt(10.5)
        r.font.name = "微软雅黑"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    return p


def code(text):
    p = doc.add_paragraph()
    p.paragraph_format.left_indent = Cm(0.4)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(6)
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:fill"), "F4F6F8")
    pPr.append(shd)
    r = p.add_run(text)
    r.font.name = "Consolas"
    r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    r.font.size = Pt(8.5)
    return p


def table(headers, rows, widths=None):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, text in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(text)
        r.bold = True
        r.font.size = Pt(9.5)
        r.font.name = "微软雅黑"
        r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        shd = OxmlElement("w:shd")
        shd.set(qn("w:val"), "clear")
        shd.set(qn("w:fill"), "DCE6F1")
        hdr[i]._tc.get_or_add_tcPr().append(shd)
    for row in rows:
        cells = t.add_row().cells
        for i, text in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            r = p.add_run(str(text))
            r.font.size = Pt(9)
            r.font.name = "微软雅黑"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


# ================= 封面区 =================
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("经营数据分析智能体")
r.bold = True
r.font.size = Pt(26)
r.font.color.rgb = DARK
r.font.name = "微软雅黑"
r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("说明文档")
r.font.size = Pt(15)
r.font.color.rgb = BLUE
r.font.name = "微软雅黑"
r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("扣子（Coze）单 Agent 自主规划 + 3 条工作流 ｜ 23 节点 ｜ 6 份代码补丁 ｜ 13 用例回归")
r.font.size = Pt(9)
r.font.color.rgb = GREY
r.font.name = "微软雅黑"
r._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")

p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
r = p.add_run("2026-11-29")
r.font.size = Pt(9)
r.font.color.rgb = GREY

# ================= 1 =================
h("1  这个智能体是做什么的")
para("一句话：把一份订单明细 Excel 变成能对话的经营看板——问数字给数字，问原因拆维度，要月报出月报；"
     "算不出来的时候明说算不出来，不编。", bold=True)
para("它解决的具体问题：中小商家或运营同学每月要回答三类问题——「这个月卖了多少」「为什么跌」「给我一份月报」。"
     "传统做法是拉透视表，耗时且口径因人而异；直接问大模型，它会把表格里的数字读错（例如把 ¥1,234.56 读成 1.0），还会自己编环比。")
para("这个智能体的做法：把「算」和「说」彻底分开——数字由代码算，模型只负责组织语言，"
     "并且所有数字必须能在工作流返回值里逐字找到。")

# ================= 2 =================
h("2  改造前的三个真实缺口")
para("这不是从零搭的项目，是从一个「能跑通但不可信」的初版改出来的。三个缺口都能复现：")
table(["缺口", "复现结果"],
      [["金额靠 SQL 直接 CAST",
        "12,240 行英文脏表：真值 432,066.70，直接 CAST 得 242,324.49，少算 43.9% 且不报错。"
        "原因是 SQLite 把 \"1,234.56\" CAST 成 1.0、把 \"¥2,345.67\" CAST 成 0.0"],
       ["环比由模型口算",
        "退款率 8.33% / 28.57%，模型用四舍五入后的值再相减得 −20.3，真实值是 −20.24"],
       ["无数据时仍输出一行",
        "问到没有数据的月份仍拼出「整体：本期 0.00，上期 0.00，变化 +0.00，变化率 +0.00%」，"
        "被解读成「本月基本持平」"]],
      widths=[4.2, 12.2])
para("对应修法：解析层清洗（补丁 D）、执行层同源建表（F）、对齐节点先算后舍（E）、贡献度三态（B）。")

# ================= 3 =================
h("3  系统架构")
if os.path.exists(IMG):
    doc.add_picture(IMG, width=Cm(16.2))
    doc.paragraphs[-1].alignment = WD_ALIGN_PARAGRAPH.CENTER
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r = p.add_run("图 1  三条工作流 + 共享执行层（绿=共享代码，黄=模型节点，紫=特有计算节点）")
    r.font.size = Pt(8.5)
    r.font.color.rgb = GREY

code("用户上传 CSV/XLSX + 提问\n"
     "        ↓\n"
     "智能体（单 Agent · 豆包 2.0 pro · 上下文 3 轮）\n"
     "   ├─ 问「为什么」          → anomaly_diag（异动归因，8 节点）\n"
     "   ├─ 要「月报 / 报表」      → report_gen（经营月报，8 节点）\n"
     "   ├─ 问「多少 / 排名 / 占比」→ file_query（取数问答，7 节点）\n"
     "   ├─ 问表结构              → file_query\n"
     "   ├─ 没上传文件            → 只提示上传，不给数字\n"
     "   └─ 闲聊 / 无关           → 固定兜底话术\n"
     "        ↓\n"
     "工作流内部统一五段式：\n"
     "   解析清洗(D) → 生成SQL(模型) → 安全校验(A) → 执行查询(F) → 差异节点(B/E) → 解读(模型)\n"
     "        ↓\n"
     "回答：结论 + 数字 + 口径说明 + 剔除说明")

para("23 个节点，其中 9 个在三处复用（解析、校验、执行）。扣子代码节点之间不能传递数据库连接，只能传字符串，"
     "所以执行层每条工作流各一份、代码同源——这是平台限制导致的重复，也是当前最大的维护成本点。")
para("三条工作流的差异只有三处：", bold=True)
table(["", "file_query", "anomaly_diag", "report_gen"],
      [["生成 SQL", "自由形态", "固定 3 列：维度 / 本期 / 上期", "固定 1 行、指标成对"],
       ["安全校验契约", "free", "dim_cur_prev", "pair_metrics"],
       ["特有计算节点", "—", "计算贡献度（B）", "对齐指标（E）"]],
      widths=[3.2, 3.6, 5.2, 4.4])

# ================= 4 =================
doc.add_page_break()
h("4  核心能力与实测样例")
h("4.1  查数", 2)
para("问：哪个品类卖得最好", indent=0.4, bold=True)
para("答：数码品类卖得最好，销售总额 13,470.37 元。家电 10,977.46 / 服饰 2,248.60 / 家居 1,301.38 / "
     "美妆 914.08 / 食品 386.76。口径：按有效订单（已付款、已完成，排除已退款、待付款）的销售总金额降序判定，统计全量数据。",
     indent=0.4)

h("4.2  归因", 2)
para("问：家电为什么掉这么多", indent=0.4, bold=True)
para("答：本期家电销售额 4,196.49 元，上期 6,780.97 元，环比下降 38.11%。", indent=0.4)
bullet("京东渠道本期无成交，减少 2,270.9 元，占整体跌幅 87.9%")
bullet("抖音渠道本期无成交，减少 2,181.12 元，占 84.4%")
bullet("APP 渠道上涨 1,867.54 元，反向抵消 72.3%")
para("关键在最后一句：不只说「跌」，还说清了谁在拖、谁在拉。")

h("4.3  月报", 2)
para("问：出一份 10 月的经营月报", indent=0.4, bold=True)
table(["指标", "本期", "上期", "变化"],
      [["销售额", "¥10,096.38", "¥19,202.27", "−47.4%"],
       ["订单数", "10 单", "17 单", "−41.2%"],
       ["客单价", "¥1,009.64", "¥1,129.55", "−10.6%"],
       ["总件数", "12 件", "21 件", "−42.9%"],
       ["退款率", "8.33%", "28.57%", "−20.24 个百分点"],
       ["新客占比", "70.00%", "41.18%", "+28.82 个百分点"]],
      widths=[3.6, 4.2, 4.2, 4.4])
para("加核心结论 + 4 条口径说明（有效订单定义、退款率分母、新客占比算法、对比基准）。")

# ================= 5 =================
h("5  指标体系与口径")
table(["指标", "计算口径", "前置字段"],
      [["销售额", "有效订单金额求和", "金额、状态"],
       ["订单数", "有效订单去重计数", "订单号、状态"],
       ["客单价", "销售额 ÷ 订单数", "金额、订单号、状态"],
       ["总件数", "有效订单件数求和", "数量、状态"],
       ["退款率", "退款单数 ÷ 当期全部订单数（分母含退款与待付款）", "状态"],
       ["新客占比", "新客有效订单数 ÷ 有效订单数", "是否新客、状态"],
       ["复购率", "复购用户数 ÷ 购买用户数", "用户 ID、订单号"],
       ["毛利率", "（销售额 − 成本）÷ 销售额", "成本、金额"]],
      widths=[3.4, 8.6, 4.4])
para("「有效订单」统一定义：状态 ∈ {已付款, 已完成}。已退款、待付款、已取消、售后中、退款中、交易关闭一律排除。",
     bold=True)
para("后两个指标当前算不出来（数据里没有用户 ID 与成本列），智能体会直接回答「无法计算」并在口径里写明缺什么——不给推测值。")

# ================= 6 =================
h("6  数据接入规范")
table(["项", "要求"],
      [["格式", ".csv / .xlsx（.xls 老格式不支持，会提示另存）"],
       ["必备列", "日期 + 金额，缺任一直接报错并说明缺什么"],
       ["列名识别", "中英文与常见 ERP 字段名均可：订单号/OrderID/InvoiceNo、下单日期/OrderDate、"
                "金额/Amount/UnitPrice、数量/Qty、状态/Status、品类/Category、渠道/Channel、是否新客/IsNewCustomer"],
       ["日期格式", "2025-10-01、2025/10/01、2025年10月1日、Excel 日期序列号，统一归一为 YYYY-MM-DD"],
       ["金额格式", "千分位、¥/￥/$/元、括号负数、全角空格，全部清洗为两位小数"],
       ["自动处理", "整行去重（同单号 + 同日期 + 同金额）；剔除空金额与负金额；"
                "重复行、空金额、负金额的数量会在回答里告知"]],
      widths=[3.2, 13.2])

# ================= 7 =================
h("7  五个关键设计决策")
table(["决策", "做法", "为什么"],
      [["计算与表达分离", "贡献度、环比、百分点差全在代码里算，模型只组织语言", "模型口算是幻觉主要来源，且不可复现"],
       ["SQL 形态契约", "同一份校验代码，靠 contract 参数适配三种契约", "三条工作流复用一份代码，避免三份分叉"],
       ["先算后舍", "百分点差用原始值相减，最后一步才舍入", "8.33 − 28.57 = −20.24；先舍成 8.3 − 28.6 会得 −20.3"],
       ["三态而非二态", "正常 / 零基期 / 无数据，各自输出明确标记", "零基期输出 +0.00% 会被读成「持平」，方向完全反了"],
       ["白名单而非黑名单", "SQL 校验用词法切分 + 表名白名单 + 危险函数判定", "子串黑名单会误杀 created_at（命中 create），真实业务表几乎必有该列"]],
      widths=[3.4, 6.6, 6.4])

# ================= 8 =================
h("8  质量保障")
table(["手段", "规模", "结果"],
      [["节点级自测", "6 份代码，共 38 个用例", "全绿（python scripts/selftest.py 一键跑）"],
       ["回归评测", "13 条用例（含 2 条历史事故复现）", "13/13 通过"],
       ["脏数据压测", "12,240 行英文脏表", "清洗后与真值逐项一致；不清洗少算 43.9%"],
       ["线上实测", "11 条真实问答", "3 条已复核全对（品类排名 / 家电归因 / 10 月月报）"],
       ["反例测试", "只有表头 / 缺金额列", "明确拒绝并说明原因，不编数字"]],
      widths=[3.4, 6.4, 6.6])
para("两次真实事故已固化为回归用例：", bold=True)
bullet("「12 列指标错位」——解读层直接拿 rows_json 自己 zip，本期与上期串行；修法是模型只接收已对齐的 metric_text")
bullet("「退款率写成 20.3 个百分点」——先舍后减；修法是先算后舍")

# ================= 9 =================
doc.add_page_break()
h("9  怎么用才有效")
para("推荐问法（带时间、带维度、带对比）：", bold=True)
for t in ["10月和9月比怎么样", "哪个品类卖得最好", "家电为什么掉这么多",
          "出一份10月的经营月报", "各渠道的销售占比是多少"]:
    bullet(t)
para("不要这样问（会得到「无法计算」或边界说明）：", bold=True)
for t in ["下个月能卖多少（不做预测）", "怎么提高销售额（不给经营建议）",
          "和行业平均比怎么样（不查外部数据）", "帮我改一下 Excel 的公式（不做表格操作）"]:
    bullet(t)

# ================= 10 =================
h("10  能力边界")
table(["不做", "原因"],
      [["不预测未来", "无时间序列模型，硬做即拍脑袋"],
       ["不给经营建议", "只基于用户数据回答，不输出行业经验"],
       ["不查外部数据", "无联网、无行业基准，结论只对该表成立"],
       ["不做多表关联", "一次一份表，不做 join"],
       ["不写数据", "全程只读，SELECT 之外一律拦截"],
       ["不出图表", "输出为文字与表格"]],
      widths=[4.2, 12.2])
para("当前限制：", bold=True)
bullet("只支持订单明细宽表；ERP 科目余额表这类长表（期间 / 科目 / 金额）会被明确拒绝，需先自行透视")
bullet("无跨会话状态：扣子沙箱每次运行独立，中间结果不落盘，每次重新下载与清洗")
bullet("单表上限 1000 行结果（超出自动截断并提示改为聚合查询）")

# ================= 11 =================
h("11  运维与迭代")
para("改动流程：", bold=True)
code("cd 01_项目源码\npython scripts/selftest.py     # 10 项检查，必须全绿\ngit add -A\ngit commit -m \"feat: ...\"")
para("发布流程：工作流发布 → 智能体发布（两步，缺一不可）。")
para("已知待办：", bold=True)
table(["优先级", "事项"],
      [["P1", "把新版 SQL 网关接入三条工作流（词法白名单 + 形态契约）"],
       ["P1", "接入「数字落地校验」：回答生成后回溯每个数字，未在事实中出现即拦截重生成"],
       ["P1", "解析层增加数据集指纹与表形态判定（明细 / 汇总），汇总表明确声明可用指标"],
       ["P2", "长表自动透视（期间 / 指标 / 金额 → 本期 / 上期）"],
       ["P2", "解析结果复用，减少一次下载与清洗"]],
      widths=[2.6, 13.8])

# ================= 12 =================
h("12  如何验证这份文档没吹牛")
para("每一条关键数字都能在仓库里复算：")
code("python eval/run_eval.py                   # 13 用例回归 + 基准值比对\n"
     "python eval/run_robustness.py             # 脏表：真值 vs 直接 CAST vs 清洗后\n"
     "python workflow_nodes/E_align_metrics.py  # 退款率 −20.24（先算后舍）\n"
     "python workflow_nodes/F_exec_sql.py       # 清洗 11,292 行 + 真值 432,066.70\n"
     "python scripts/selftest.py                # 以上全部汇总")

doc.save(OUT)
print(OUT, os.path.getsize(OUT))
