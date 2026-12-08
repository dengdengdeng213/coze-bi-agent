# Git 与 GitHub 使用说明

> 状态：**已上线** —— <https://github.com/dengdengdeng213/coze-bi-agent>（Public，main 分支，40+ 次提交 / 80 个文件）
> 账号 `dengdengdeng213`（id 363941218，2026-12-02 注册）。提交作者已统一改写为 `邓斐 <363941218+dengdengdeng213@users.noreply.github.com>`，所以 37 条提交都会挂在这个账号的头像下。
> 全程不需要 PAT、不需要 GitHub Desktop、不需要管理员权限。

---

## 一、这台机器上装了什么

| 组件 | 位置 / 版本 | 用途 |
|---|---|---|
| Git | `D:\软件\Git`，2.56.1.windows.1 | 主程序，已在系统 PATH 里 |
| Git Bash | `D:\软件\Git\git-bash.exe` | 需要 `bash` 时用（一般用不到） |
| Git Credential Manager | `ucrt64\bin\git-credential-manager.exe` | **现在用的主力**：浏览器登录一次，令牌存 Windows 凭据管理器 |
| Git LFS | `ucrt64\bin\git-lfs.exe` | 以后要传数据集/大文件时用 |
| OpenSSH | `D:\软件\Git\usr\bin\ssh.exe` | SSH 连接 GitHub（备用路线） |
| SSH 密钥 | `C:\Users\dengdengdeng111\.ssh\id_ed25519`（ed25519，无口令） | 备用路线，公钥**尚未注册**到账号 |
| 系统代理 | `127.0.0.1:7897`（系统设置里已开） | GitHub 走的必经通道，见第二节 |

> 之前用 winget 装 Git 失败（`InternetOpenUrl() failed`，GitHub 下载被挡），
> 但这台机器 `D:\软件\Git` 早就装好了 Git 2.56.1，只是当时那个终端 PATH 是旧的。
> 结论：不用重装，`D:\软件\Git\cmd` 在 PATH 里即可。

## 二、这台机器的网络实况（2026-12-08 实测，别重复踩）

| 通道 | 结果 | 结论 |
|---|---|---|
| `https://github.com` 直连 | 被 reset（`code=000`、`Connection was reset`） | **git 走 HTTPS 直连必失败** |
| `https://github.com` 经 `127.0.0.1:7897` | `200` | **推送走这条** |
| `https://api.github.com` 直连 | `200`（走代理反而 403，出口 IP 被限流） | 建仓库/查状态用**直连** |
| `github.com:22` | TCP 通，`Permission denied (publickey)` | 只是公钥没注册，不是被封 |
| `ssh.github.com:443` | TCP 通，同样 `publickey` 拒绝 | 备用端口，已写进 `known_hosts` |

所以本仓库的本地配置里固定了一条：

```ini
[http "https://github.com"]
    proxy = http://127.0.0.1:7897
```

代理端口变了（换 Clash 配置/换软件）就要同步改这一条，否则推到一半卡住超时。

## 三、日常推送：一条命令

```powershell
cd C:\Users\dengdengdeng111\Desktop\coze-项目智能体\01_项目源码
powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1
```

脚本做完整链路：读身份 → 从凭据管理器取令牌 → 探测代理 → 远端仓库不存在就用 API 建一个 Public 空仓库 → 写 origin 与代理 → `git push -u origin main`。

参数：

```powershell
-Proxy http://127.0.0.1:7897   # 显式指定代理（自动探测失败时）
-NoProxy                      # 强制直连（这台机器会失败，仅排错用）
-RepoName other-name          # 换仓库名
```

## 四、手动三条命令（不想用脚本时）

```powershell
cd C:\Users\dengdengdeng111\Desktop\coze-项目智能体\01_项目源码
$env:HTTPS_PROXY = "http://127.0.0.1:7897"   # 不设就是前面那个 reset
git add -A
git commit -m "feat(nodes): …"
git push
```

首次已做过 `-u`，之后 `git push` 即可。

## 五、远端布局（两个远端，别搞混）

| 远端 | 地址 | 说明 |
|---|---|---|
| `origin` | `https://github.com/dengdengdeng213/coze-bi-agent.git` | **主**，简历上用的是这个 |
| `gitee`  | `https://gitee.com/dengdengdeng221/coze-data-management.git` | 旧占位，从未推送过，留着不碍事 |

想删掉 gitee：`git remote remove gitee`。

## 六、改用 SSH（可选，以后想免代理再看）

公钥（贴到 <https://github.com/settings/ssh/new>，Title 随便写）：

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILZQD+aPyhJgpOjMhF2V/o5vZ/8h1OmKYgSZX6rQV/Q8 dengdengdeng111@users.noreply.github.com
```

> 现有令牌的权限是 `gist, repo, workflow`，**没有** `admin:public_key`，所以脚本没法替你调 API 注册公钥，这一步只能在网页点。

注册后验证（`ssh -T` 退出码 1 是正常的，GitHub 不给 shell）：

```powershell
ssh -T git@github.com        # 出现 Hi dengdengdeng213! 即成功
git remote set-url origin git@github.com:dengdengdeng213/coze-bi-agent.git
git push -u origin main
```

`~/.ssh/config` 已写好（`IdentityFile C:/Users/dengdengdeng111/.ssh/id_ed25519`、`ServerAliveInterval 30`）。

## 七、日常命令速查

```bash
git status                     # 现在改了哪些文件
git diff                       # 看具体改动
git add -A                     # 全部暂存（含删除）
git commit -m "feat: xxx"      # 提交
git push                       # 推到 GitHub
git pull --rebase              # 在网页上改过 README 时先拉
git log --oneline -10          # 最近 10 条提交
git checkout -- <文件>          # 丢弃未提交的改动
```

提交信息按本仓库既有风格：`feat(nodes): …` / `fix(eval): …` / `docs: …` / `chore: …`。

推之前先跑自测，全绿再提交：

```powershell
python scripts/selftest.py     # 10 项，最后一行应打印「全部通过」
```

## 八、常踩的坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `git: command not found` | 终端是安装前打开的，PATH 是旧的 | 关掉重开；VS Code 重启 |
| `Recv failure: Connection was reset` | 没走代理就直连 github.com | 设 `HTTPS_PROXY`，或跑 `scripts\github_push.ps1` |
| `remote: Repository not found` | 远端还没建，或账号/仓库名不对 | 跑 `github_push.ps1`（会自动建）；或网页新建 |
| `Permission denied (publickey)` | 走 SSH 但公钥没注册 | 贴公钥；或干脆用 HTTPS |
| `Host key verification failed` | 首次连 ssh.github.com | `ssh-keyscan -p 443 ssh.github.com >> ~/.ssh/known_hosts`（已做） |
| `HTTP 403` 调 API | 代理出口 IP 被限流 | 带 token 访问，且 api 走直连 |
| `fatal: remote origin already exists` | 已加过远端 | `git remote set-url origin <地址>` |
| 令牌失效（`Authentication failed`） | GCM 里的 OAuth 令牌过期/被撤销 | 删掉 Windows 凭据管理器里的 `git:https://github.com`，再 push 一次会弹浏览器登录 |
| 文件名显示 `\344\270\255` | `core.quotepath=true` | 已设 `false` |
| 推送卡住/超时 | 代理没开或端口变了 | 查 `127.0.0.1:7897` 是否在听，改 `http.https://github.com.proxy` |
| 大文件被拒（100MB） | GitHub 单文件上限 | `git lfs track "*.xlsx"` |

## 九、和简历的关系

仓库已推上去，简历里可以写「GitHub / 在线演示」了（在线试用链接等扣子发布后用 `python scripts/set_link.py --site <链接>` 填）。

两点价值：

1. **commit 历史本身就是证据**：40+ 条按模块分开的提交，比「一次性上传所有文件」可信得多；
2. **Actions 会跑自测**：`Actions` 标签里 selftest 通过（Py3.8 / 3.11 两档），等于给「我做了回归评测」这句话盖了个可验证的章。

> 改写作者之前打了本地标签 `backup-pre-author-rewrite`（指向改写前的 `18896a8`）。
> 确认远端没问题后可以删：`git tag -d backup-pre-author-rewrite`。
