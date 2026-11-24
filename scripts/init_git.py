# -*- coding: utf-8 -*-
"""
初始化 Git 仓库并按逻辑分组提交
============================================================
为什么用脚本而不是手敲 git：
  1) 这台机器暂时没有 git（winget 拉 GitHub 安装包失败），用 dulwich 生成的是
     标准 .git，装好 git 之后可以直接 `git log` / `git push`，无兼容问题；
  2) 提交分组写死在代码里，等于把「提交规范」也纳管了 —— 以后重构还能复用。

用法
    python scripts/init_git.py                       # 用默认作者
    python scripts/init_git.py --name "邓斐" --email "you@example.com"
    python scripts/init_git.py --check                # 只看分组，不写仓库

依赖
    pip install dulwich   （仅本地生成仓库用；仓库本身不依赖它）
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 每组 = (提交信息, 路径列表)
COMMITS = [
    ("chore: 初始化仓库骨架（gitignore + 一键自测）", [
        ".gitignore",
        "scripts/selftest.py",
    ]),
    ("docs: 架构分层、三条工作流链路与设计取舍", [
        "docs/01_架构.md",
        "docs/02_全流程说明.md",
        "docs/img/architecture.png",
        "docs/img/flow_file_query.png",
        "docs/img/flow_anomaly_diag.png",
        "docs/img/flow_report_gen.png",
    ]),
    ("docs: 四次事故复盘 + 评测方法 + 对齐节点修复记录", [
        "docs/03_事故复盘.md",
        "docs/04_评测方法.md",
        "docs/12_report_gen_对齐指标修复.md",
        "docs/history_11_report_gen_v1.md",
    ]),
    ("data: 40 行可复现基线数据与自检脚本", [
        "data/README.md",
        "data/orders_cn_40.csv",
        "data/orders_cn_40.xlsx",
        "data/rebuild_baseline.py",
    ]),
    ("prompts: 人设、报表 SQL 生成与报表解读提示词", [
        "prompts/README.md",
        "prompts/01_persona.md",
        "prompts/03_interpret_anomaly.md",
        "prompts/04_generate_sql_report.md",
        "prompts/05_interpret_report.md",
    ]),
    ("feat(nodes): SQL 网关 + 贡献度三态 + 数字落地校验", [
        "workflow_nodes/README.md",
        "workflow_nodes/A_sql_guard.py",
        "workflow_nodes/B_contrib_fix.py",
        "workflow_nodes/C_grounding_guard.py",
    ]),
    ("feat(metrics): 指标语义层，口径进 catalog、SQL 走模板", [
        "metrics/metrics_catalog.json",
        "metrics/semantic_layer.py",
    ]),
    ("feat(eval): 回归评测，期望值现算 + 事故复现负例", [
        "eval/run_eval.py",
        "eval/collect_answers.py",
        "eval/answers/answers.json",
    ]),
    ("docs: 发布勾选清单与 40 秒演示脚本，补 README", [
        "README.md",
        "docs/05_发布与演示.md",
        "scripts/init_git.py",
    ]),
]


def main():
    name, email = "dengdengdeng111", "dengdengdeng111@users.noreply.github.com"
    if "--name" in sys.argv:
        name = sys.argv[sys.argv.index("--name") + 1]
    if "--email" in sys.argv:
        email = sys.argv[sys.argv.index("--email") + 1]
    ident = ("%s <%s>" % (name, email)).encode("utf-8")

    missing = []
    for msg, paths in COMMITS:
        for p in paths:
            if not os.path.exists(os.path.join(ROOT, p)):
                missing.append(p)
    if missing:
        print("以下文件不存在，先补齐再提交：")
        for p in missing:
            print("  -", p)
        return 1

    if "--check" in sys.argv:
        total = sum(len(p) for _, p in COMMITS)
        print("将创建 %d 个提交，覆盖 %d 个文件：" % (len(COMMITS), total))
        for i, (msg, paths) in enumerate(COMMITS, 1):
            print("  %d. %s  (%d files)" % (i, msg, len(paths)))
        return 0

    try:
        from dulwich import porcelain
        from dulwich.repo import Repo
    except ImportError:
        print("缺少 dulwich：pip install dulwich\n"
              "或安装 Git 后手动执行 `git init` + `git add .` + `git commit`")
        return 1

    git_dir = os.path.join(ROOT, ".git")
    if not os.path.exists(git_dir):
        porcelain.init(ROOT)
        print("已初始化 .git")
    repo = Repo(ROOT)

    for msg, paths in COMMITS:
        porcelain.add(repo, paths=paths)
        sha = porcelain.commit(repo, message=msg.encode("utf-8"), author=ident, committer=ident)
        print("  %s  %s" % (sha.decode()[:8], msg))

    print("\n完成。以下命令装好 Git 后可直接用：")
    print("  git log --oneline")
    print("  git remote add origin <你的仓库地址> && git push -u origin master")
    return 0


if __name__ == "__main__":
    sys.exit(main())
