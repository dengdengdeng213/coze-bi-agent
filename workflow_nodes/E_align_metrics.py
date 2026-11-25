# -*- coding: utf-8 -*-
"""
补丁 E · 对齐指标（替换 report_gen 的「对齐指标」节点）
============================================================
现有对齐节点解决了「让模型自己做 12 组 zip」的问题，但留了三个坑：

  1. 百分点差用**四舍五入后的值**再相减 → 退款率 8.33/28.57 被算成
     「8.3 − 28.6 = −20.3」，真实值是 −20.24（线上实测已复现）。
  2. 列不成对时**静默丢弃**：本期有、上期没有的指标直接消失；
     多出来的列（如「同比」）也被忽略，没人知道。
  3. 只输出一段文本，模型仍要自己从文本里抓数字 —— 没有结构化 facts
     给下游的数字落地校验用。

本版：
  · 用原始值算百分点差，最后一步才舍入（20.24 而不是 20.3）
  · 列不成对 → 输出 align_ok=false 与具体原因，不静默丢
  · 同时输出 facts_json（供 C 校验器逐项回溯）
  · 全空行 → 明确返回「该时间段没有数据」，而不是拼出半张空报表

扣子节点配置
  输入：columns(String) rows_json(String)
        period_cur(String) period_prev(String)   ← 可选，从生成SQL节点带过来
  输出：metric_text(String) facts_json(String)
        align_ok(Boolean) align_err(String) metric_count(Number)
"""

import json
import re

try:
    Args  # noqa
    Output  # noqa
except NameError:
    class Args(object):
        params = {}

    Output = dict

RATE_KEY = ("率", "占比")
INT_KEY = ("订单数", "总件数", "人数", "单量")


def to_num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "").replace("，", "")
    if s == "" or s.lower() in ("none", "null", "nan", "-"):
        return None
    s = s.replace("¥", "").replace("￥", "").replace("%", "")
    try:
        return float(s)
    except Exception:
        return None


def money(n):
    return "{:,.2f}".format(n)


def num(n, is_int=False):
    return "{:,.0f}".format(n) if is_int else "{:,.2f}".format(n)


def align(columns, rows, period_cur="", period_prev=""):
    cols = [str(c).strip() for c in columns if str(c).strip()]
    if not cols:
        return {"align_ok": False, "align_err": "没有列名（columns 为空）", "metric_text": "",
                "facts_json": "{}", "metric_count": 0}
    if not rows:
        return {"align_ok": False, "align_err": "结果为空：该时间段没有数据",
                "metric_text": "", "facts_json": "{}", "metric_count": 0}

    row = rows[0] if isinstance(rows[0], list) else rows
    cur, prev, unpaired = {}, {}, []
    for i, name in enumerate(cols):
        val = row[i] if i < len(row) else None
        if name.startswith("本期"):
            cur[name[2:]] = val
        elif name.startswith("上期"):
            prev[name[2:]] = val
        else:
            unpaired.append(name)

    pairs = [k for k in cur if k in prev]
    only_cur = [k for k in cur if k not in prev]
    only_prev = [k for k in prev if k not in cur]

    if not pairs:
        return {"align_ok": False,
                "align_err": "列名不成对：找不到「本期X / 上期X」配对（当前列：%s）" % "、".join(cols[:8]),
                "metric_text": "", "facts_json": "{}", "metric_count": 0}

    lines, metrics, all_null = [], [], True
    for k in pairs:
        c, p = to_num(cur[k]), to_num(prev[k])
        if c is not None or p is not None:
            all_null = False
        is_rate = any(x in k for x in RATE_KEY)
        is_int = any(x in k for x in INT_KEY)

        pct = None
        if c is not None and p not in (None, 0):
            pct = round((c - p) / p * 100, 1)

        if is_rate:
            pp = None
            if c is not None and p is not None:
                pp = round(c - p, 2)          # 先算后舍：8.33 − 28.57 = −20.24
            if c is None:
                lines.append("%s：本期 —" % k)
            elif p is None:
                lines.append("%s：本期 %.2f%%，上期 —" % (k, c))
            else:
                lines.append("%s：本期 %.2f%%，上期 %.2f%%，变化 %+.2f 个百分点" % (k, c, p, pp))
        else:
            if c is None:
                lines.append("%s：本期 —" % k)
            elif p is None:
                lines.append("%s：本期 %s，上期 —，环比 无法计算" % (k, num(c, is_int)))
            elif p == 0:
                lines.append("%s：本期 %s，上期 0，环比 无法计算" % (k, num(c, is_int)))
            else:
                lines.append("%s：本期 %s，上期 %s，环比 %+.1f%%"
                             % (k, num(c, is_int), num(p, is_int), pct))

        metrics.append({"name": k, "cur": c, "prev": p, "is_rate": is_rate,
                        "is_int": is_int, "pct": pct, "pp": (round(c - p, 2) if is_rate and c is not None and p is not None else None)})

    if all_null:
        return {"align_ok": False, "align_err": "所有指标值都为空：该时间段没有数据",
                "metric_text": "", "facts_json": "{}", "metric_count": 0}

    errs = []
    if only_cur:
        errs.append("只有本期没有上期：%s" % "、".join(only_cur))
    if only_prev:
        errs.append("只有上期没有本期：%s" % "、".join(only_prev))
    if unpaired:
        errs.append("未按「本期/上期」命名的列（已忽略）：%s" % "、".join(unpaired))

    facts = {
        "kind": "metrics",
        "period_cur": period_cur or "",
        "period_prev": period_prev or "",
        "metrics": metrics,
        "total": {},
        "dims": [],
        "warnings": errs,
    }
    return {
        "align_ok": True,
        "align_err": "；".join(errs),
        "metric_text": "\n".join(lines),
        "facts_json": json.dumps(facts, ensure_ascii=False),
        "metric_count": len(metrics),
    }


async def main(args: Args) -> Output:
    p = args.params
    raw_cols = p.get("columns") or ""
    cols = [c.strip() for c in str(raw_cols).split(",") if c.strip()]
    try:
        raw = p.get("rows_json") or "[]"
        rows = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except Exception:
        rows = []
    return align(cols, rows, p.get("period_cur") or "", p.get("period_prev") or "")


# ---------------- 本地自测 ----------------
if __name__ == "__main__":
    cols = ["本期订单数", "上期订单数", "本期销售额", "上期销售额", "本期总件数", "上期总件数",
            "本期客单价", "上期客单价", "本期退款率", "上期退款率", "本期新客占比", "上期新客占比"]
    rows = [["10", "17", "10096.38", "19202.27", "12", "21",
             "1009.64", "1129.55", "8.33", "28.57", "70.0", "41.18"]]
    r = align(cols, rows, "2025-10", "2025-09")
    print("=== 正常月报 ===")
    print(r["metric_text"])
    print("align_ok=%s metric_count=%s err=%s" % (r["align_ok"], r["metric_count"], r["align_err"]))

    bad_cols = ["本期销售额", "上期销售额", "本期同比销售额", "本期订单数"]
    bad_rows = [["10096.38", "19202.27", "80.1", "10"]]
    rb = align(bad_cols, bad_rows)
    print("\n=== 列不成对 ===")
    print(rb["metric_text"])
    print("align_ok=%s err=%s" % (rb["align_ok"], rb["align_err"]))

    print("\n=== 空数据 ===")
    re_ = align(cols, [[""] * 12])
    print("align_ok=%s err=%s" % (re_["align_ok"], re_["align_err"]))

    print("\n=== 零基期 ===")
    rz = align(["本期销售额", "上期销售额"], [["100.00", "0"]])
    print(rz["metric_text"])
