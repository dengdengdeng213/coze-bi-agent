# -*- coding: utf-8 -*-
"""
补丁 B · 计算贡献度（替换 anomaly_diag 节点⑥）
============================================================
现有实现有 4 个会在真实数据上直接出错的缺口，全部可复现：

  1) 上期为 0 时，`rate = 0.0`，输出「变化率 +0.00%」。
     实际是「无法计算」——业务里新上线的品类、新开的店第一个月就是 0 基期，
     这种表会被解读成「持平」，整段归因方向反了。
  2) 本期与上期都为空（问到没有数据的月份）时，仍输出一行
     「整体：本期 0.00，上期 0.00，变化 +0.00，变化率 +0.00%」，
     模型拿到这行会写成「本月基本持平」。正确做法是显式标记无数据。
  3) change == 0 时 direction 落到「涨幅」（因为 change < 0 不成立），
     文案变成「涨幅最大：…，占整体变化的 0.0%」。
  4) 只回传自然语言 contrib_text，不回暖结构化 facts。
     模型要自己从整段文本里再抓数字 → 这就是 report_gen 那次
     「本期/上期串行」的同款风险，只是还没爆。

本版做法：
  - 三态处理：正常 / 零基期 / 无数据，各自输出明确标记；
  - 同时输出 facts_json（结构化），供解读层 + 数字落地校验节点使用；
  - 贡献度恒为正，方向单独用字段表达；反向抵消单独标记；
  - 增出 main_dim / main_share，让模型不必自己挑「最大项」。

扣子节点配置
  输入：rows_json(String) ← 执行SQL / rows_json
        columns(String)   ← 执行SQL / columns
  输出：contrib_text(String) facts_json(String) cur_total(Number)
        prev_total(Number) total_rate(Number) dim_count(Number)
        state(String) main_dim(String) main_share(Number)
"""

import json

try:  # 扣子运行时注入；本地自测兜底
    Args  # noqa
    Output  # noqa
except NameError:
    class Args(object):
        params = {}

    Output = dict


def to_num(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "").replace("，", "").replace("¥", "").replace("￥", "").replace("%", "")
    if s == "" or s.lower() in ("none", "null", "nan"):
        return None
    try:
        return float(s)
    except Exception:
        return None


def compute(rows, cols):
    cols = [c.strip() for c in str(cols or "").split(",") if c.strip()]
    if not rows or len(cols) < 3:
        return {
            "state": "bad_shape",
            "contrib_text": "无法解析对比数据：SQL 必须输出 3 列（维度 / 本期 / 上期），当前 %d 列。" % len(cols),
            "facts_json": "{}", "cur_total": 0.0, "prev_total": 0.0,
            "total_rate": 0.0, "dim_count": 0, "main_dim": "", "main_share": 0.0,
        }

    items = []
    cur_total = prev_total = 0.0
    dropped = 0
    for r in rows:
        if not isinstance(r, list) or len(r) < 3:
            dropped += 1
            continue
        dim = str(r[0]) if r[0] not in (None, "") else "未知"
        cur = to_num(r[1]) or 0.0
        prev = to_num(r[2]) or 0.0
        cur_total += cur
        prev_total += prev
        items.append([dim, cur, prev])

    if not items:
        return {
            "state": "bad_shape",
            "contrib_text": "对比数据为空：SQL 必须输出 3 列（维度 / 本期 / 上期），本次返回 %d 行但均不符合该形态。"
                            % len(rows),
            "facts_json": "{}", "cur_total": 0.0, "prev_total": 0.0,
            "total_rate": 0.0, "dim_count": 0, "main_dim": "", "main_share": 0.0,
        }

    change = cur_total - prev_total
    head = ""
    rate = None

    # --- 三态判定：无数据 / 零基期 / 正常 ---
    if abs(cur_total) < 1e-9 and abs(prev_total) < 1e-9:
        state = "no_data"
        rate = None
        head = "本期与上期均无有效成交（金额合计为 0），不存在环比，请先确认所选时间段是否在数据覆盖范围内。"
    elif abs(prev_total) < 1e-9:
        state = "zero_base"
        rate = None
        head = ("上期金额为 0，环比与贡献度均无法计算；只能说明本期发生了什么，"
                "不能得出「增长」或「下降」的结论。")
    else:
        state = "ok"
        rate = change / prev_total * 100

    if abs(change) < 1e-9:
        direction = "持平"
    elif change < 0:
        direction = "跌幅"
    else:
        direction = "涨幅"

    lines = []
    if state == "ok":
        lines.append("整体：本期 %.2f，上期 %.2f，变化 %+.2f，变化率 %+.2f%%"
                     % (cur_total, prev_total, change, rate))

    dims = []
    if state == "ok":
        for dim, cur, prev in sorted(items, key=lambda x: x[1] - x[2]):
            d = cur - prev
            share = abs(d) / abs(change) * 100 if change else 0.0
            if d * change < 0:
                tag = "反向抵消 %.1f%%" % share
                side = "opposite"
            else:
                tag = "占整体%s %.1f%%" % (direction, share)
                side = "same"
            dims.append({"dim": dim, "cur": round(cur, 2), "prev": round(prev, 2),
                         "change": round(d, 2), "share": round(share, 1), "side": side})
        lines.append("维度拆解（按变化额从低到高）：")
        for x in dims:
            tag = ("反向抵消 %.1f%%" % x["share"]) if x["side"] == "opposite" \
                else ("占整体%s %.1f%%" % (direction, x["share"]))
            lines.append("- %s：本期 %.2f，上期 %.2f，变化 %+.2f，%s"
                         % (x["dim"], x["cur"], x["prev"], x["change"], tag))
    else:
        for dim, cur, prev in items:
            dims.append({"dim": dim, "cur": round(cur, 2), "prev": round(prev, 2),
                         "change": round(cur - prev, 2), "share": None, "side": None})

    main_dim, main_share = "", None
    if change and state == "ok":
        same = [x for x in dims if x["side"] == "same"]
        if same:
            m = max(same, key=lambda x: abs(x["change"]))
            main_dim, main_share = m["dim"], m["share"]

    body = [head] + lines
    if state == "ok":
        if main_dim:
            body.append("")
            body.append("%s最大：「%s」，占整体变化的 %.1f%%。" % (direction, main_dim, main_share))
        else:
            body.append("整体虽然变化，但没有任何维度与整体同向，主因无法在单维度上归因（属于各维度互相抵消）。")
        offset = [x["dim"] for x in dims if x["side"] == "opposite"]
        body.append("反向抵消项：" + ("、".join(offset) if offset else "无"))
        body.append("同向%s的维度数：%d（共 %d 个维度）"
                    % (direction, sum(1 for x in dims if x["side"] == "same"), len(dims)))

    facts = {
        "kind": "contrib",
        "state": state,
        "total": {"cur": round(cur_total, 2), "prev": round(prev_total, 2),
                  "change": round(change, 2), "rate": None if rate is None else round(rate, 2)},
        "dims": dims,
        "main_dim": main_dim,
        "main_share": main_share,
        "dim_count": len(dims),
    }
    return {
        "state": state,
        "contrib_text": "\n".join(body),
        "facts_json": json.dumps(facts, ensure_ascii=False),
        "cur_total": round(cur_total, 2),
        "prev_total": round(prev_total, 2),
        # 扣子的 Number 变量不接受 null：不可计算时返回 0.0，
        # 语义由 state（zero_base / no_data）表达，facts_json 里保留 null。
        "total_rate": 0.0 if rate is None else round(rate, 2),
        "dim_count": len(dims),
        "main_dim": main_dim,
        "main_share": 0.0 if main_share is None else main_share,
        "dims": dims,          # 供本地评测用；扣子里不声明这个输出即可
    }


async def main(args: Args) -> Output:
    p = args.params
    raw = p.get("rows_json") or "[]"
    try:
        rows = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except Exception:
        rows = []
    return compute(rows, p.get("columns") or "")


if __name__ == "__main__":
    # 数据来自 示例_店铺订单_40行.csv 的真实拆解结果
    real = [["数码", 4154.79, 9315.58], ["家电", 4196.49, 6780.97], ["服饰", 848.69, 1399.91],
            ["家居", 440.05, 861.33], ["美妆", 294.84, 619.24], ["食品", 161.52, 225.24]]
    new_cat = [["新品类A", 1200.0, 0.0], ["老品类B", 800.0, 1500.0]]
    zero_base = [["新品类A", 500.0, 0.0], ["新品类B", 300.0, 0.0]]
    empty = [["家电", None, None], ["数码", 0, 0]]
    for name, rows in [("正常月份", real), ("单维度零基期", new_cat), ("整体零基期", zero_base),
                       ("空月份", empty), ("形态错误", [[1, 2]])]:
        r = compute(rows, "维度,本期,上期")
        print("=== %s === state=%s total_rate=%s main=%s/%s" %
              (name, r["state"], r["total_rate"], r["main_dim"], r["main_share"]))
        print(r["contrib_text"])
        print()
