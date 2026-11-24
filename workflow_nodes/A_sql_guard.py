# -*- coding: utf-8 -*-
"""
补丁 A · SQL 网关（替换现有「安全校验」节点）
============================================================
为什么换掉现有的校验：
  现有实现 = 前缀正则 + 关键词黑名单 + 数分号 + 补 LIMIT。
  三个真实缺口：
    1) 子串匹配会误杀 —— 英文列名 `created_at` 命中黑名单 create，
       `updated_at` 命中 update，`deleted_flag` 命中 delete，整条查询被拒。
       真实业务表几乎必有这三列，等于「换个文件就跑不通」。
    2) 只判「是不是 SELECT」，不判「SQL 形态对不对」。
       anomaly_diag 要求固定 3 列（维度/本期/上期），report_gen 要求 1 行、
       每列「本期+上期」成对。现在列数错了（4 列 / 6 列）代码节点只判断
       len(cols) < 3，多出来的列被静默丢掉，贡献度按错的列算，答案照样输出。
    3) 不校验表名与函数 —— `UNION SELECT name FROM sqlite_master`、
       `SELECT load_extension(...)`、`SELECT readfile('/etc/passwd')`
       都不在关键词黑名单里。

新做法的思路：不猜关键词，做词法切分 + 白名单。
  - 先切词（注释、字符串、双引号标识符、数字、标识符、标点分别成 token），
    字符串字面量里的「删除」不会被当关键字；
  - 只放行单条 SELECT；表引用必须 ⊆ {user_data}；
  - 危险函数按「后接括号」判定，不误伤列名；
  - 按 contract 校验形态：'free' / 'dim_cur_prev'（3 列）/ 'pair_metrics'（两两成对）；
  - 强制 LIMIT，超 1000 改 1000。

扣子节点配置
  输入：sql_json (String) ← 生成SQL / sql_json
        contract (String) ← 固定值，file_query 填 free，anomaly_diag 填 dim_cur_prev，
                            report_gen 填 pair_metrics
  输出：ok(Boolean) sql(String) errors(String) tables_used(String)
        assumptions(String) contract_ok(Boolean)  ← 新增，供后续节点判断
"""

import json
import re

try:  # 扣子运行时注入 Args / Output；本地自测时兜底
    Args  # noqa
    Output  # noqa
except NameError:
    class Args(object):
        params = {}

    Output = dict

TABLE = "user_data"
MAX_SQL_LEN = 4000
MAX_ROWS = 1000

TOKEN_RE = re.compile(
    r"""
      (?P<ws>\s+)
    | (?P<comment>--[^\n]*|/\*.*?\*/)
    | (?P<str>'(?:[^']|'')*')
    | (?P<qident>"(?:[^"]|"")*")
    | (?P<num>\d+(?:\.\d+)?)
    | (?P<ident>[A-Za-z_\u4e00-\u9fa5][A-Za-z0-9_$\u4e00-\u9fa5]*)
    | (?P<punct>[(),.;*+\-/%<>=!|&~])
    | (?P<other>.)
    """,
    re.S | re.X,
)

# 语句级禁止（按 token 判定，不看子串）
FORBIDDEN_KW = {
    "insert", "update", "delete", "drop", "alter", "create", "truncate",
    "grant", "revoke", "attach", "detach", "pragma", "vacuum", "reindex",
    "replace", "trigger", "into", "transaction", "commit", "rollback",
    "savepoint", "analyze",
}
# 函数级禁止（必须紧跟左括号才判定，避免误杀 created_at 之类列名）
FORBIDDEN_FN = {
    "load_extension", "readfile", "writefile", "edit", "fts3_tokenizer",
    "sqlite_readfile", "sqlite_writefile",
}


def tokenize(sql):
    """返回 [(kind, text)]，丢掉空白与注释。"""
    toks = []
    for m in TOKEN_RE.finditer(sql):
        kind = m.lastgroup
        if kind in ("ws", "comment"):
            continue
        toks.append((kind, m.group()))
    return toks


def split_top_level(toks, sep=","):
    """按顶层逗号切分（括号内的逗号不算）。"""
    parts, cur, depth = [], [], 0
    for kind, text in toks:
        if kind == "punct" and text == "(":
            depth += 1
        elif kind == "punct" and text == ")":
            depth -= 1
        if kind == "punct" and text == sep and depth == 0:
            parts.append(cur)
            cur = []
        else:
            cur.append((kind, text))
    if cur:
        parts.append(cur)
    return parts


def lower_words(toks):
    return [t.lower() for k, t in toks if k == "ident"]


def check(sql, contract="free"):
    errors = []
    notes = []
    tables = []

    if not sql or not sql.strip():
        return {"ok": False, "sql": "", "errors": "SQL 为空", "tables_used": "", "contract_ok": False}
    if len(sql) > MAX_SQL_LEN:
        return {"ok": False, "sql": sql, "errors": "SQL 过长（%d 字符）" % len(sql),
                "tables_used": "", "contract_ok": False}

    toks = tokenize(sql)
    if not toks:
        return {"ok": False, "sql": sql, "errors": "SQL 无法解析", "tables_used": "", "contract_ok": False}

    # ---- 1. 单语句 ----
    semis = [i for i, (k, t) in enumerate(toks) if k == "punct" and t == ";"]
    if len(semis) > 1 or (len(semis) == 1 and semis[0] != len(toks) - 1):
        errors.append("只允许单条语句")

    # ---- 2. 必须是 SELECT 开头 ----
    if not (toks[0][0] == "ident" and toks[0][1].lower() == "select"):
        errors.append("只允许 SELECT 开头（当前：%s）" % toks[0][1])

    # ---- 3. 禁止关键字 ----
    for w in lower_words(toks):
        if w in FORBIDDEN_KW:
            errors.append("出现禁止关键字：%s" % w)

    # ---- 4. 禁止危险函数（ident 紧跟 '('）----
    for i, (k, t) in enumerate(toks):
        if k == "ident" and t.lower() in FORBIDDEN_FN:
            if i + 1 < len(toks) and toks[i + 1][1] == "(":
                errors.append("出现禁止函数：%s()" % t)

    # ---- 5. 表引用白名单 ----
    for i, (k, t) in enumerate(toks):
        if k == "ident" and t.lower() in ("from", "join"):
            j = i + 1
            while j < len(toks) and toks[j][0] == "ident" and toks[j][1].lower() in ("main", "temp"):
                j += 1
            if j < len(toks):
                name = toks[j][1]
                if toks[j][0] == "qident":
                    name = name.strip('"')
                tables.append(name)
    for name in tables:
        if name.lower() != TABLE:
            errors.append("只能查询 %s 表（发现：%s）" % (TABLE, name))
    if not tables:
        notes.append("未识别到 FROM，可能不是查询表")

    # ---- 6. 形态契约 ----
    contract_ok = True
    if contract == "dim_cur_prev":
        sel = [t for t in toks]
        try:
            si = next(i for i, (k, t) in enumerate(sel) if k == "ident" and t.lower() == "select")
            fi = next(i for i, (k, t) in enumerate(sel) if k == "ident" and t.lower() == "from")
            items = split_top_level(sel[si + 1:fi])
        except StopIteration:
            items = []
        if len(items) != 3:
            contract_ok = False
            errors.append("异动拆解 SQL 必须是 3 列（维度/本期/上期），当前 %d 列" % len(items))
        if any(k == "ident" and t.lower() == "group" for k, t in toks):
            pass  # 异动拆解需要 GROUP BY，放行
    elif contract == "pair_metrics":
        try:
            si = next(i for i, (k, t) in enumerate(toks) if k == "ident" and t.lower() == "select")
            fi = next(i for i, (k, t) in enumerate(toks) if k == "ident" and t.lower() == "from")
            items = split_top_level(toks[si + 1:fi])
        except StopIteration:
            items = []
        if any(k == "ident" and t.lower() == "group" for k, t in toks):
            contract_ok = False
            errors.append("月报 SQL 不允许 GROUP BY（必须只出 1 行）")
        if len(items) < 2 or len(items) % 2 != 0:
            contract_ok = False
            errors.append("月报 SQL 的指标列必须成对出现（本期+上期），当前 %d 列" % len(items))
        # 别名前缀检查
        alias_prefix = 0
        for item in items:
            words = [t for k, t in item if k in ("ident", "qident")]
            if words and (words[-1].startswith("本期") or words[-1].startswith("上期")):
                alias_prefix += 1
        if items and alias_prefix * 2 < len(items):
            notes.append("部分列别名未以「本期/上期」开头，对齐节点可能取不到值")

    # ---- 7. 强制 LIMIT ----
    fixed = sql
    lim = re.search(r"(?is)\blimit\s+(\d+)\s*$", sql.strip())
    if lim:
        if int(lim.group(1)) > MAX_ROWS:
            fixed = re.sub(r"(?is)\blimit\s+\d+\s*$", "LIMIT %d" % MAX_ROWS, sql.strip())
            notes.append("LIMIT 超过 %d，已收紧" % MAX_ROWS)
    else:
        fixed = sql.strip().rstrip(";") + " LIMIT %d" % MAX_ROWS
        notes.append("自动补 LIMIT %d" % MAX_ROWS)

    return {
        "ok": len(errors) == 0,
        "sql": fixed,
        "errors": "；".join(errors),
        "tables_used": ",".join(sorted(set(tables))),
        "contract_ok": contract_ok and len(errors) == 0,
        "notes": "；".join(notes),
    }


# ------------------------- 扣子节点入口 -------------------------
async def main(args: Args) -> Output:
    p = args.params
    raw = p.get("sql_json") or "{}"
    contract = (p.get("contract") or "free").strip()
    try:
        obj = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except Exception:
        # 模型偶尔在 JSON 外面套 ```json 代码块
        m = re.search(r"\{.*\}", str(raw), re.S)
        try:
            obj = json.loads(m.group()) if m else {}
        except Exception:
            obj = {}
    sql = (obj.get("sql") or "").strip()
    assumptions = obj.get("assumptions") or []
    if isinstance(assumptions, list):
        assumptions = "；".join(str(a) for a in assumptions)

    r = check(sql, contract)
    return {
        "ok": r["ok"],
        "sql": r["sql"],
        "errors": r["errors"],
        "tables_used": r["tables_used"],
        "assumptions": assumptions,
        "contract_ok": r["contract_ok"],
    }


# ------------------------- 本地自测 -------------------------
if __name__ == "__main__":
    cases = [
        ("合法取数", 'SELECT "品类", SUM(CAST("金额" AS REAL)) FROM user_data GROUP BY "品类" LIMIT 10', "free", True),
        ("英文列名不再误杀", 'SELECT created_at, updated_at, deleted_flag FROM user_data LIMIT 5', "free", True),
        ("堆叠语句", 'SELECT 1 FROM user_data LIMIT 1; DROP TABLE user_data', "free", False),
        ("注释绕过", 'SELECT 1 FROM user_data /* ; drop table user_data */ LIMIT 1', "free", True),
        ("读系统表", 'SELECT name FROM sqlite_master', "free", False),
        ("UNION 越权", 'SELECT "品类" FROM user_data UNION SELECT name FROM sqlite_master', "free", False),
        ("文件读取函数", 'SELECT readfile(\'/etc/passwd\') FROM user_data', "free", False),
        ("扩展加载", 'SELECT load_extension(\'evil\')', "free", False),
        ("形态：3列通过", 'SELECT "品类" AS 维度, SUM(1) AS 本期, SUM(2) AS 上期 FROM user_data GROUP BY "品类"', "dim_cur_prev", True),
        ("形态：4列拦截", 'SELECT "品类", SUM(1), SUM(2), SUM(3) FROM user_data GROUP BY "品类"', "dim_cur_prev", False),
        ("形态：月报奇数列表", 'SELECT COUNT(1) AS 本期订单数, SUM(1) AS 本期销售额, SUM(2) AS 上期销售额 FROM user_data', "pair_metrics", False),
        ("形态：月报带 GROUP BY 拦截", 'SELECT COUNT(1) AS 本期订单数, COUNT(2) AS 上期订单数, SUM(1) AS 本期销售额, SUM(2) AS 上期销售额 FROM user_data GROUP BY "品类"', "pair_metrics", False),
    ]
    ok = 0
    for name, sql, contract, expect in cases:
        r = check(sql, contract)
        flag = "PASS" if r["ok"] == expect else "FAIL"
        ok += flag == "PASS"
        print("[%s] %-22s ok=%-5s %s" % (flag, name, r["ok"], r["errors"] or r.get("notes", "")))
    print("\n自测：%d/%d 通过" % (ok, len(cases)))
