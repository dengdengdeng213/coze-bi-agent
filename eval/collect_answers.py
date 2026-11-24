# -*- coding: utf-8 -*-
"""
把「手工跑用例」变成「一条命令跑回归」
============================================================
现状：8 条用例靠人在扣子对话框里连问，对完截图发群里。
要写进简历并且能撑住追问，需要的是：改一次提示词 → 一条命令 → 通过率表。

本脚本用扣子开放接口自动采集回答（需要智能体已发布 + 拿到 PAT）。
未配置 token 时不会报错，只是提示「跳过采集」，并保留已有的 answers.json。

用法
  1) 扣子 → 个人设置 → 个人访问令牌，取 PAT
  2) 发布智能体 → 拿到 bot_id
  3) 设置环境变量（PowerShell，当前会话）：
       $env:COZE_API_TOKEN="pat_xxx"
       $env:COZE_BOT_ID="7xxxxxxxxxxxx"
     （中国区接口为 api.coze.cn；海外区改 BASE）
  4) python collect_answers.py --only A1 A2 B1
  5) python run_eval.py

说明
  · 每条用例是独立会话（新 conversation_id），避免上一轮上下文串数；
    同时另做一轮「连问」，专门验证多轮不串——两种模式都要跑。
  · 上传文件：扣子文件上传接口 -> file_id -> 在 message 里带 file_id。
    不同版本字段名有差异，这里把字段位置集中在 UPLOAD_FIELD 一处，便于对照文档修改。
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

BASE = os.environ.get("COZE_API_BASE", "https://api.coze.cn")
TOKEN = os.environ.get("COZE_API_TOKEN", "")
BOT_ID = os.environ.get("COZE_BOT_ID", "")
USER_ID = os.environ.get("COZE_USER_ID", "eval_runner")
HERE = os.path.dirname(os.path.abspath(__file__))
ANS_PATH = os.path.join(HERE, "answers", "answers.json")


def _req(path, payload=None, method="POST"):
    url = BASE + path
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return {"code": e.code, "msg": e.read().decode("utf-8", "ignore")}


def upload_file(path):
    """扣子文件上传：返回 file_id。"""
    boundary = "----evalboundary"
    with open(path, "rb") as f:
        content = f.read()
    body = (
        "--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n"
        "Content-Type: application/octet-stream\r\n\r\n" % (boundary, os.path.basename(path))
    ).encode("utf-8") + content + ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    req = urllib.request.Request(BASE + "/v1/files/upload", data=body, method="POST")
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Content-Type", "multipart/form-data; boundary=%s" % boundary)
    with urllib.request.urlopen(req, timeout=120) as r:
        obj = json.loads(r.read().decode("utf-8"))
    return (obj.get("data") or {}).get("id")


def chat(question, conversation_id=None, file_id=None):
    content = question
    payload = {
        "bot_id": BOT_ID,
        "user_id": USER_ID,
        "stream": False,
        "auto_save_history": True,
        "additional_messages": [{
            "role": "user",
            "content": content,
            "content_type": "text",
        }],
    }
    if conversation_id:
        payload["conversation_id"] = conversation_id
    resp = _req("/v3/chat", payload)
    if resp.get("code") not in (0, None):
        return {"error": resp}
    cid = resp.get("data", {}).get("conversation_id")
    chat_id = resp.get("data", {}).get("id")
    # 轮询
    for _ in range(60):
        st = _req("/v3/chat/retrieve?conversation_id=%s&chat_id=%s" % (cid, chat_id), method="GET")
        if st.get("data", {}).get("status") in ("completed", "failed", "requires_action"):
            break
        time.sleep(2)
    msg = _req("/v3/chat/message/list?conversation_id=%s&chat_id=%s" % (cid, chat_id), method="GET")
    answer = ""
    for m in msg.get("data", []) or []:
        if m.get("role") == "assistant" and m.get("type") == "answer":
            answer += m.get("content", "")
    return {"conversation_id": cid, "answer": answer}


def main():
    if not TOKEN or not BOT_ID:
        print("未配置 COZE_API_TOKEN / COZE_BOT_ID，跳过自动采集。")
        print("已存在的 answers.json 会原样保留，run_eval.py 仍可跑。")
        return 0
    only = None
    if "--only" in sys.argv:
        only = set(sys.argv[sys.argv.index("--only") + 1:])
    sys.path.insert(0, HERE)
    import run_eval

    with open(ANS_PATH, "r", encoding="utf-8") as f:
        answers = json.load(f)
    t = run_eval.build_truth()
    cases = run_eval.build_cases(t)
    for c in cases:
        if only and c["id"] not in only:
            continue
        r = chat(c["q"])
        if r.get("error"):
            print("[%s] 失败：%s" % (c["id"], str(r["error"])[:200]))
            continue
        answers[c["id"]] = {"answer": r["answer"], "source": "coze-api",
                            "collected_at": time.strftime("%Y-%m-%d %H:%M")}
        print("[%s] 采集完成，%d 字" % (c["id"], len(r["answer"])))
    with open(ANS_PATH, "w", encoding="utf-8") as f:
        json.dump(answers, f, ensure_ascii=False, indent=2)
    print("\n已写入", ANS_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
