# -*- coding: utf-8 -*-
"""
补丁 C · 数字落地校验（新增节点，插在「解读」与「结束」之间）
============================================================
为什么必须有这一层：
  现在整套系统对「模型有没有编数字」的唯一防线是提示词里的一句「禁止编造」。
  但没有任何一步去检查答案。而项目自己记录过的两次真实事故，
  全都是靠人眼看验收用例发现的：
    · report_gen：把上期 17 单当本期，算出「+70.0%」，结论整套跟着错；
    · 归因：「服饰贡献 73.1%」—— 这个数只存在于提示词示例里。
  提示词约束是概率性的，验收用例是人力的。中间缺一个确定性闸门。

本节点做三件事（都是确定性的，不调用模型）：
  1) 数字落地：把答案里出现的每个数字，逐个对照 facts（结构化事实）与由事实
     可推导出的值（环比、百分点差、占比、四舍五入变体）。对不上 → 违规。
  2) 断言绑定：出现「环比 +X%」「变化 X 个百分点」时，拿它所在那一句的主语指标
     去核对，而不是拿全局所有指标的数值去碰运气。
     （否则：订单数环比 +70% 恰好等于新客占比的环比 70%，会被判为合法。）
  3) 标签绑定：检查「指标名 → 后面那个数字」的配对。
     订单数 后面紧跟 17（上期值）且没写「上期」，判为错位 —— 直接抓住那次事故。

使用方式（扣子）
  输入：answer(String)      ← 解读节点
        facts_json(String)  ← 计算贡献度 / 对齐指标 的 facts_json
        metric_text(String) ← 没有 facts_json 时降级解析
        period(String)      ← 如 "2025-10|2025-09"，用于放行日期里的年月日
  输出：ok(Boolean) violations(String) report(String) ungrounded(String)
  接法：ok=false → 条件分支 → 重生成一次 / 或返回「本次结果未通过校验，请换个问法」

注意（写进简历时要诚实）：
  这是启发式闸门，不是形式化证明。它能挡住「凭空数字」「本期上期错位」「环比乱写」，
  挡不住「数字对但因果说反」——后者要靠 facts 把方向也结构化
  （B 补丁已输出 side / 反向抵消项），并让解读层只允许引用、不允许推断。
"""

import json
import re

try:  # 扣子运行时注入 Args / Output；本地自测兜底
    Args  # noqa
    Output  # noqa
except NameError:
    class Args(object):
        params = {}

    Output = dict

NUM_RE = re.compile(r"(?<![\d.])[-+]?\d[\d,，]*(?:\.\d+)?")
DATE_RE = re.compile(r"\d{4}\s*[-/年]\s*\d{1,2}\s*(?:[-/月]\s*\d{1,2}\s*日?)?")
RATE_KEY = ("率", "占比")
PREV_MARK = ("上期", "上月", "去年", "同期", "前一")


def to_num(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "").replace("，", "")
    if s == "" or s.lower() in ("none", "null", "nan"):
        return None
    try:
        return float(s)
    except Exception:
        return None


def parse_metric_text(text):
    """降级路径：把「指标：本期 X，上期 Y，环比 Z%」解析成结构化事实。"""
    metrics = []
    for line in str(text or "").splitlines():
        m = re.match(r"\s*([^：:]+)[：:]\s*本期\s*([-+\d.,]+)\s*%?.*?上期\s*([-+\d.,]+|无)\s*%?", line)
        if not m:
            continue
        name = m.group(1).strip()
        cur = to_num(m.group(2))
        prev = to_num(m.group(3)) if m.group(3) != "无" else None
        pm = re.search(r"环比\s*([-+]?\d+(?:\.\d+)?)\s*%", line)
        ppm = re.search(r"变化\s*([-+]?\d+(?:\.\d+)?)\s*个百分点", line)
        metrics.append({
            "name": name, "cur": cur, "prev": prev,
            "is_rate": any(k in name for k in RATE_KEY),
            "pct": float(pm.group(1)) if pm else None,
            "pp": float(ppm.group(1)) if ppm else None,
        })
    return {"kind": "metrics", "metrics": metrics, "total": {}, "dims": []}


def build_allowed(facts, period):
    """由事实推出「答案里允许出现的数值集合」。"""
    vals = [0.0, 100.0]

    def add(v):
        if v is None:
            return
        try:
            v = float(v)
        except Exception:
            return
        vals.append(v)
        vals.append(abs(v))

    total = facts.get("total") or {}
    for k in ("cur", "prev", "change", "rate"):
        add(total.get(k))

    for m in facts.get("metrics") or []:
        cur, prev = to_num(m.get("cur")), to_num(m.get("prev"))
        add(cur)
        add(prev)
        add(m.get("pct"))
        add(m.get("pp"))
        if cur is not None and prev not in (None, 0):
            add((cur - prev) / prev * 100)
            add(cur / prev * 100)
        if cur is not None and prev is not None:
            add(cur - prev)
            add(cur + prev)

    for d in facts.get("dims") or []:
        for k in ("cur", "prev", "change", "share"):
            add(d.get(k))
    add(facts.get("dim_count"))

    for n in NUM_RE.findall(str(period or "")):
        add(to_num(n))

    # --- 展示误差：答案常写 1 位小数，而事实是 2 位 ---
    # 例：退款率 8.33% / 28.57%，答案写「8.3%」「较上期下降 20.3pct」
    #     20.3 = 8.3 - 28.6（先四舍五入再相减），不能判为编造
    extra = []
    for v in list(vals):
        for nd in (0, 1, 2):
            try:
                extra.append(round(v, nd))
            except Exception:
                pass
    for m in facts.get("metrics") or []:
        cur, prev = to_num(m.get("cur")), to_num(m.get("prev"))
        if cur is not None and prev is not None and m.get("is_rate"):
            extra.append(round(round(cur, 1) - round(prev, 1), 1))
    vals.extend(extra)
    vals.extend(abs(v) for v in extra)   # 「下降 20.3pct」是幅度表述，不带负号
    return vals


def grounded(x, allowed, tol=0.051):
    for v in allowed:
        if abs(x - v) <= tol:
            return True
        if abs(v) >= 1000 and abs(x - v) / abs(v) < 0.0007:  # 大额四舍五入 / 万元口径
            return True
    return False


def check(answer, facts, period=""):
    answer = str(answer or "")
    violations = []
    if not answer.strip():
        return {"ok": False, "violations": "答案为空", "report": "答案为空，无可校验内容。", "ungrounded": ""}

    allowed = build_allowed(facts, period)
    masked = DATE_RE.sub(" <date> ", answer)   # 期间日期不算「结论数字」

    # ---------- 1. 数字落地 ----------
    ungrounded = []
    total_nums = 0
    for m in NUM_RE.finditer(masked):
        x = to_num(m.group().replace("+", ""))
        if x is None:
            continue
        total_nums += 1
        ctx = masked[max(0, m.start() - 6):m.end() + 6]
        if re.search(r"(维度|个品类|个渠道|个字段|列)", ctx) and 0 <= x <= 50:
            continue
        # 列表序号（"1. 有效订单…"）不是结论数字
        line_start = masked.rfind("\n", 0, m.start()) + 1
        if not masked[line_start:m.start()].strip() and masked[m.end():m.end() + 1] in (".", "、", ")"):
            continue
        if 2000 <= x <= 2100 or (1 <= x <= 12 and "月" in masked[m.end():m.end() + 2]):
            continue
        if grounded(x, allowed):
            continue
        if m.group().strip() not in ungrounded:
            ungrounded.append(m.group().strip())
    if ungrounded:
        violations.append("未经数据支撑的数字：%s" % "、".join(ungrounded))

    # ---------- 2. 环比 / 百分点断言：按「所在那句的主语」核对 ----------
    name_objs = [(m.get("name") or "", m) for m in (facts.get("metrics") or []) if m.get("name")]

    def local_metric(pos):
        line_start = masked.rfind("\n", 0, pos) + 1
        seg = masked[line_start:pos]
        best = (None, None)
        for name, obj in name_objs:
            idx = seg.rfind(name)
            if idx >= 0 and (best[0] is None or idx > best[0]):
                best = (idx, obj)
        return best[1]

    def pcts_of(obj):
        out = []
        cur, prev = to_num(obj.get("cur")), to_num(obj.get("prev"))
        if cur is not None and prev not in (None, 0):
            out.append(round((cur - prev) / prev * 100, 2))
        if obj.get("pct") is not None:
            out.append(round(float(obj["pct"]), 2))
        res = []
        for v in out:
            if not any(abs(v - x) < 0.06 for x in res):
                res.append(v)
        return res

    for pm in re.finditer(r"环比\s*([-+]?\d+(?:\.\d+)?)\s*%", masked):
        v = float(pm.group(1))
        obj = local_metric(pm.start())
        cand = pcts_of(obj) if obj else []
        if cand and not any(abs(v - p) <= 0.26 for p in cand):
            violations.append("环比数值与数据不符：%s 的环比写作 %+.1f%%，按数据算应为 %s"
                              % (obj.get("name"), v, "、".join("%+.1f%%" % p for p in cand)))

    for pm in re.finditer(r"([-+]?\d+(?:\.\d+)?)\s*(?:个百分点|pct|pp)", masked):
        v = float(pm.group(1))
        obj = local_metric(pm.start())
        cand = []
        if obj:
            cur, prev = to_num(obj.get("cur")), to_num(obj.get("prev"))
            if cur is not None and prev is not None:
                cand.append(cur - prev)
            if obj.get("pp") is not None:
                cand.append(float(obj["pp"]))
        # 业务上常说「下降 20.3 个百分点」：只比绝对值，避免把幅度表述判成错
        mags = [abs(c) for c in cand]
        if mags and not any(abs(abs(v) - c) <= 0.26 for c in mags):
            violations.append("百分点差与数据不符：%s 写作 %+.2f 个百分点，按数据应为 %.2f"
                              % (obj.get("name"), v, mags[0]))

    # ---------- 3. 标签绑定：指标名 后面那个数字必须是它自己的值 ----------
    facts_items = []
    for m in facts.get("metrics") or []:
        facts_items.append((m.get("name") or "", m))
    for d in facts.get("dims") or []:
        facts_items.append((d.get("dim") or "", d))

    for name, obj in facts_items:
        if not name:
            continue
        for om in re.finditer(re.escape(name), masked):
            # 只在「同一个句子/同一行」里找指标后面的第一个数字：
            #   太长会把下一行的口径序号当月值（实测：新客占比 → 抓到口径里的 "1."）
            #   太短会把 56.7 截成 5（实测：数码贡献 56.7%）
            window = masked[om.end():om.end() + 24]
            cut = False
            for sep in ("\n", "。", "；", "｜", "|"):
                idx = window.find(sep)
                if idx != -1:
                    window = window[:idx]
                    cut = True
            nm = NUM_RE.search(window)
            if not nm:
                continue
            if nm.end() >= len(window) and not cut:   # 数字被窗口边界切断
                continue
            # 「退款率较 9 月大幅下降」——这里 9 是月份，不是退款率的值
            if re.match(r"\s*(月|年|日)", masked[om.end() + nm.end():om.end() + nm.end() + 4]):
                continue
            x = to_num(nm.group().replace("+", ""))
            if x is None:
                continue
            pre = window[:nm.start()].rstrip()
            nxt = window[nm.end():nm.end() + 1]
            # 口径公式里的「总额 × 100%」不是指标值
            if pre.endswith(("×", "*", "÷", "/")):
                continue
            if x == 100 and nxt == "%":
                continue
            cand = [to_num(obj.get(k)) for k in ("cur", "prev", "change", "share")]
            cand = [c for c in cand if c is not None]
            if any(abs(x - c) <= 0.051 for c in cand):
                prev, cur = to_num(obj.get("prev")), to_num(obj.get("cur"))
                if (prev is not None and cur is not None
                        and abs(x - prev) <= 0.051 and abs(x - cur) > 0.051):
                    before = masked[max(0, om.start() - 10):om.start()] + window[:nm.start()]
                    if not any(k in before for k in PREV_MARK):
                        violations.append("本期/上期疑似错位：%s 后面紧跟 %s，等于上期值（本期应为 %g）"
                                          % (name, nm.group(), cur))
                continue
            violations.append("标签与数值对不上：%s 附近出现 %s（本期 %s / 上期 %s）"
                              % (name, nm.group(), obj.get("cur"), obj.get("prev")))

    lines = ["答案中数字 %d 个，未落地 %d 个。" % (total_nums, len(ungrounded))]
    for v in violations:
        lines.append("- " + v)
    if not violations:
        lines.append("- 全部数字与标签均可回溯到结构化事实。")

    return {
        "ok": len(violations) == 0,
        "violations": "；".join(violations),
        "report": "\n".join(lines),
        "ungrounded": "、".join(ungrounded),
    }


async def main(args: Args) -> Output:
    p = args.params
    raw = p.get("facts_json") or ""
    try:
        facts = json.loads(raw) if raw else {}
    except Exception:
        facts = {}
    if not facts:
        facts = parse_metric_text(p.get("metric_text") or "")
    return check(p.get("answer") or "", facts, p.get("period") or "")


# ------------------------- 本地自测 -------------------------
if __name__ == "__main__":
    contrib_facts = {
        "kind": "contrib",
        "total": {"cur": 10096.38, "prev": 19202.27, "change": -9105.89, "rate": -47.42},
        "dims": [
            {"dim": "数码", "cur": 4154.79, "prev": 9315.58, "change": -5160.79, "share": 56.7},
            {"dim": "家电", "cur": 4196.49, "prev": 6780.97, "change": -2584.48, "share": 28.4},
            {"dim": "服饰", "cur": 848.69, "prev": 1399.91, "change": -551.22, "share": 6.1},
            {"dim": "家居", "cur": 440.05, "prev": 861.33, "change": -421.28, "share": 4.6},
            {"dim": "美妆", "cur": 294.84, "prev": 619.24, "change": -324.40, "share": 3.6},
            {"dim": "食品", "cur": 161.52, "prev": 225.24, "change": -63.72, "share": 0.7},
        ],
        "main_dim": "数码", "main_share": 56.7, "dim_count": 6,
    }
    metric_facts = {
        "kind": "metrics",
        "metrics": [
            {"name": "销售额", "cur": 10096.38, "prev": 19202.27, "is_rate": False, "pct": -47.4, "pp": None},
            {"name": "订单数", "cur": 10, "prev": 17, "is_rate": False, "pct": -41.2, "pp": None},
            {"name": "客单价", "cur": 1009.64, "prev": 1129.55, "is_rate": False, "pct": -10.6, "pp": None},
            {"name": "退款率", "cur": 8.33, "prev": 28.57, "is_rate": True, "pct": None, "pp": -20.24},
            {"name": "新客占比", "cur": 70.0, "prev": 41.18, "is_rate": True, "pct": None, "pp": 28.82},
        ],
        "total": {}, "dims": [],
    }
    good_report = """【10月 经营月报】

销售额 ¥10,096.38（环比 -47.4%）
订单数 10 单（环比 -41.2%）
客单价 ¥1,009.64（环比 -10.6%）
退款率 8.3%（上期 28.6%）
新客占比 70.0%（上期 41.2%）

结论：本期销售额与订单数均环比下跌，属需求侧问题，订单量减少是主因。
口径：本期 2025-10-01 至 2025-10-31，上期 2025-09-01 至 2025-09-30。"""
    bad_report = """【10月 经营月报】
销售额 ¥10,096.38（环比 -47.4%）
订单数 17 单（环比 +70.0%）
结论：订单数大幅增长但销售额下滑，核心原因是客单价下降，结构问题。"""
    good_contrib = ("本期 10 月销售额环比下降 47.42%，主要原因是数码品类销售额大幅下滑，"
                    "该品类对整体销售额下跌的贡献度为 56.7%；其余品类（家电、服饰、家居、美妆、食品）"
                    "销售额均呈下跌趋势，无反向增长的品类抵消下跌影响。")
    bad_contrib = "本期销售额环比下降 47.42%，主因是服饰品类，贡献 73.1%，另外数码上涨抵消了部分跌幅。"
    refused = "无法计算复购率：当前表缺少用户唯一标识字段（如用户 ID、会员号），建议补充后再统计。"

    # 线上真实输出（2026-11-24 扣子实测）。这四条曾经把校验器打出 4 个误报，
    # 现在固定成回归用例，防止以后改规则又退回去。
    real_report = """【2025 年 10 月 经营月报】
核心指标表现
销售额｜¥10,096.38｜-47.4%
订单数｜10 单｜-41.2%
客单价｜¥1,009.64｜-10.6%
退款率｜8.3%｜较上期下降 20.3pct
新客占比｜70.0%｜较上期上升 28.8pct
核心结论：本月销售额、订单数均出现明显环比下滑，核心原因是订单量减少，属于需求侧问题。不过运营端有明显改善：退款率较 9 月大幅下降，且新客占比显著提升，说明拉新效果较好。
* 口径说明：
1. 有效订单定义为状态为「已付款」「已完成」的订单，已排除待付款、已退款订单；
2. 退款率 = 当月已退款订单数 / 当月全部状态订单总数 × 100%；
3. 新客占比 = 当月有效订单中新客订单数 / 当月有效订单总数 × 100%；
4. 对比基准为 2025 年 9 月数据。"""
    real_contrib = ("2025 年 10 月销售额环比下降 47.42%，核心原因及各品类贡献如下：\n"
                    "1. 最主要影响因素：数码品类销售额大幅下滑，贡献了 56.7% 的整体下跌幅度，是 10 月销售额下降的核心原因。\n"
                    "2. 其他协同因素：家电、服饰、家居、美妆、食品品类销售额均同步出现下滑，共同拉低了整体销售表现，"
                    "无品类实现反向增长抵消跌幅。\n"
                    "* 口径说明：以上为 2025 年 10 月与 9 月的环比分析，按品类维度拆解销售额差异。")

    cases = [
        ("正确月报", good_report, metric_facts, True),
        ("含口径列表的真实月报", real_report, metric_facts, True),
        ("文档记录的事故月报", bad_report, metric_facts, False),
        ("正确归因", good_contrib, contrib_facts, True),
        ("真实归因（贡献 56.7%）", real_contrib, contrib_facts, True),
        ("幻觉归因", bad_contrib, contrib_facts, False),
        ("拒答（无数字）", refused, metric_facts, True),
    ]
    ok = 0
    for name, ans, facts, expect in cases:
        r = check(ans, facts, "2025-10|2025-09")
        flag = "PASS" if r["ok"] == expect else "FAIL"
        ok += flag == "PASS"
        print("[%s] %-16s ok=%-5s %s" % (flag, name, r["ok"], r["violations"]))
    print("\n自测：%d/%d 通过" % (ok, len(cases)))
