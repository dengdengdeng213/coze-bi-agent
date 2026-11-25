# -*- coding: utf-8 -*-
"""
把「在线试用 / GitHub / 演示视频」写进 README
============================================================
发布之后，简历里要用的是链接；README 里也要能点开。手改容易漏，所以做成一条命令。

用法
    python scripts/set_link.py --site https://www.coze.cn/store/bot/1234567890
    python scripts/set_link.py --repo https://github.com/yourname/coze-bi-agent
    python scripts/set_link.py --site <链接> --repo <仓库> --commit

    演示视频：把 mp4 放到 docs/img/demo.mp4，再加 --demo 即可生成引用

它会替换 README.md 里 <!-- LINKS:START --> 与 <!-- LINKS:END --> 之间的内容。
没有这两个标记就报错，不会乱改文件。
"""

import argparse
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
README = os.path.join(ROOT, "README.md")
START, END = "<!-- LINKS:START -->", "<!-- LINKS:END -->"


def build_block(site, repo, demo_path):
    parts = []
    if site:
        parts.append("**[▶ 在线试用](%s)**" % site)
    if repo:
        parts.append("**[GitHub](%s)**" % repo)
    if demo_path:
        parts.append("[演示视频](%s)" % demo_path)
    if not parts:
        return "**在线试用**：（未填写）　｜　**GitHub**：（未填写）"
    return "　｜　".join(parts)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--site", default="", help="扣子智能体网页链接")
    ap.add_argument("--repo", default="", help="GitHub 仓库地址")
    ap.add_argument("--demo", action="store_true", help="引用 docs/img/demo.mp4（存在才生效）")
    ap.add_argument("--commit", action="store_true", help="改完自动 git commit")
    a = ap.parse_args()

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    with open(README, "r", encoding="utf-8") as f:
        text = f.read()

    if START not in text or END not in text:
        print("README 里找不到 %s / %s 标记，先补上再运行" % (START, END))
        return 1

    demo_path = ""
    if a.demo:
        p = os.path.join(ROOT, "docs", "img", "demo.mp4")
        if os.path.exists(p):
            demo_path = "docs/img/demo.mp4"
        else:
            print("提示：docs/img/demo.mp4 还不存在，本次不写演示链接")

    head, rest = text.split(START, 1)
    _, tail = rest.split(END, 1)
    new = head + START + "\n" + build_block(a.site, a.repo, demo_path) + "\n" + END + tail

    if new == text:
        print("内容没有变化")
        return 0

    with open(README, "w", encoding="utf-8") as f:
        f.write(new)
    print("README 已更新：")
    for line in build_block(a.site, a.repo, demo_path).split("\n"):
        print("  " + line)

    if a.commit:
        subprocess.run(["git", "-C", ROOT, "add", "README.md"], check=False)
        subprocess.run(["git", "-C", ROOT, "commit", "-q", "-m",
                        "docs: 填入在线试用与仓库链接"], check=False)
        print("已提交")
    else:
        print("（要一起提交就加 --commit）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
