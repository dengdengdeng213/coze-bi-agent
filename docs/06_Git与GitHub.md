# Git 与 GitHub 使用说明

> 状态：**已上线，两条推送通道都通** —— <https://github.com/dengdengdeng213/coze-bi-agent>（Public，main 分支，40+ 次提交 / 80 个文件，CI 全绿）
> 账号 `dengdengdeng213`（id 363941218，2026-12-02 注册）。提交作者已统一改写为 `邓斐 <363941218+dengdengdeng213@users.noreply.github.com>`，所有提交都挂在这个账号下。
> **SSH 公钥已注册**（2026-12-08，标题 `coze-DF`，指纹 `SHA256:Ta7oyaoIVCFtgqPhBG7Nav9ou2zg/sCt4AezEBUYj1c`），`ssh -T` 返回 `Hi dengdengdeng213!`。

---

## 一、这台机器上装了什么

| 组件 | 位置 / 版本 | 用途 |
|---|---|---|
| Git | `D:\软件\Git`，2.56.1.windows.1 | 主程序，已在系统 PATH 里 |
| Git Bash | `D:\软件\Git\git-bash.exe` | 需要 `bash` 时用（一般用不到） |
| Git Credential Manager | `ucrt64\bin\git-credential-manager.exe` | HTTPS 通道的令牌来源（浏览器登录一次即可） |
| Git LFS | `ucrt64\bin\git-lfs.exe` | 以后要传数据集/大文件时用 |
| OpenSSH | `D:\软件\Git\usr\bin\ssh.exe` | **SSH 通道（现在的主通道）** |
| SSH 密钥 | `C:\Users\dengdengdeng111\.ssh\id_ed25519`（ed25519，无口令） | 私钥，不落网络 |
| 公钥 | 同目录 `id_ed25519.pub` | 已贴到 GitHub（标题 `coze-DF`） |
| 系统代理 | `127.0.0.1:7897`（系统设置里已开） | HTTPS 通道 + 查 API 时用 |

> 之前用 winget 装 Git 失败（`InternetOpenUrl() failed`，GitHub 下载被挡），
> 但这台机器 `D:\软件\Git` 早就装好了 Git 2.56.1，只是当时那个终端 PATH 是旧的。
> 结论：不用重装，`D:\软件\Git\cmd` 在 PATH 里即可。

## 二、这台机器的网络实况（2026-12-08 实测，别重复踩）

| 通道 | 结果 | 结论 |
|---|---|---|
| SSH `git@github.com:22` | 认证已通，但**部分 IP（如 20.205.243.166）会被 reset** | 不稳定，不作为默认 |
| SSH `ssh.github.com:443` | 稳定，`26b8dc9` 拉取/推送都成功 | **默认走这条** |
| `https://github.com` 直连 | 被 reset（`code=000`） | HTTPS 直连必失败 |
| `https://github.com` 经 `127.0.0.1:7897` | `200` | HTTPS 通道走这条 |
| `https://api.github.com` 直连 | `200`（走代理反而 403，出口 IP 被限流） | 建仓库/查状态用**直连** |

`~/.ssh/config` 已经把 `github.com` 映射到 443：

```
Host github.com
  HostName ssh.github.com
  Port 443
  User git
  IdentityFile C:/Users/dengdengdeng111/.ssh/id_ed25519
  IdentitiesOnly yes
  ServerAliveInterval 30
  ServerAliveCountMax 3
  ConnectionAttempts 3

Host github.com-22          # 想强制走 22 端口时用这个别名
  HostName github.com
  Port 22
  ...
```

所以 `git@github.com:...` 这种地址实际走的是 443，不用改远端地址。仓库本地配置里还留着 HTTPS 的代理：

```ini
[http "https://github.com"]
    proxy = http://127.0.0.1:7897
```

代理端口变了（换 Clash 配置/换软件）就要同步改这一条，否则 HTTPS 通道会卡住超时；SSH 通道不受影响。

## 三、日常推送：一条命令

```powershell
cd C:\Users\dengdengdeng111\Desktop\coze-项目智能体\01_项目源码
powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1
```

默认 `-Mode auto`：origin 是 `git@…` 就走 SSH（先 `ssh -T` 自检），是 `https://…` 就走 HTTPS（取令牌 → 探代理 → 仓不存在就用 API 建一个 Public 空仓）。两种都做过端到端验证。

```powershell
-Mode ssh                      # 强制 SSH
-Mode https                    # 强制 HTTPS（令牌 + 代理）
-Proxy http://127.0.0.1:7897   # 显式指定代理
-NoProxy                       # 强制直连（这台机器会失败，仅排错用）
-RepoName other-name           # 换仓库名
```

> 坑：`github_push.ps1` 必须存成 **UTF-8 with BOM**。PowerShell 5.1 读无 BOM 的 UTF-8 脚本会把中文按 GBK 解，整片乱码 + 语法错。

## 四、手动两条命令（不想用脚本时）

```powershell
cd C:\Users\dengdengdeng111\Desktop\coze-项目智能体\01_项目源码
git add -A
git commit -m "feat(nodes): …"
git push                     # origin 是 SSH，直接推，不需要代理
```

HTTPS 备用通道：

```powershell
$env:HTTPS_PROXY = "http://127.0.0.1:7897"
git push
```

## 五、远端布局（两个远端，别搞混）

| 远端 | 地址 | 说明 |
|---|---|---|
| `origin` | `git@github.com:dengdengdeng213/coze-bi-agent.git` | **主**，SSH 通道，简历上用的是这个 |
| `gitee`  | `https://gitee.com/dengdengdeng221/coze-data-management.git` | 旧占位，从未推送过，留着不碍事 |

想删掉 gitee：`git remote remove gitee`。

## 六、两条通道怎么切

```powershell
# 切 SSH（默认已是这个）
git remote set-url origin git@github.com:dengdengdeng213/coze-bi-agent.git

# 切 HTTPS（代理挂了/换机器没带私钥时用）
git remote set-url origin https://github.com/dengdengdeng213/coze-bi-agent.git
git config --local "http.https://github.com.proxy" "http://127.0.0.1:7897"
```

自检：

```powershell
ssh -T git@github.com       # 出现 Hi dengdengdeng213! 即通（退出码 1 是正常的，GitHub 不给 shell）
git ls-remote --heads origin
```

多台机器想共用同一把钥匙：把 `id_ed25519`（私钥）拷到新机器的 `~/.ssh/`，权限收紧，`~/.ssh/config` 照抄一份即可。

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
| `Connection reset by 20.205.243.166 port 22` | 22 端口部分 IP 被 reset | 再推一次，或确认 `~/.ssh/config` 已映射到 `ssh.github.com:443` |
| `Recv failure: Connection was reset`（HTTPS） | 没走代理直连 github.com | 设 `HTTPS_PROXY`，或改用 SSH |
| `Permission denied (publickey)` | 公钥没注册到当前账号 | `ssh -T git@github.com` 自查；贴公钥到 `/settings/ssh/new` |
| `Host key verification failed` | 首次连 ssh.github.com | `ssh-keyscan -p 443 ssh.github.com >> ~/.ssh/known_hosts`（已做） |
| `Repository not found` | 远端还没建，或账号/仓库名不对 | 跑 `github_push.ps1 -Mode https`（会自动建） |
| `HTTP 403` 调 API | 代理出口 IP 被限流 | 带 token 访问，且 api 走直连 |
| 脚本中文乱码 + 语法错 | .ps1 少了 UTF-8 BOM | 用 UTF-8 with BOM 保存（本仓库脚本已带） |
| 令牌失效（`Authentication failed`） | GCM 里的 OAuth 令牌过期/被撤销 | 删掉 Windows 凭据管理器里的 `git:https://github.com`，再 push 会弹浏览器登录；或直接用 SSH |
| 文件名显示 `\344\270\255` | `core.quotepath=true` | 已设 `false` |
| 大文件被拒（100MB） | GitHub 单文件上限 | `git lfs track "*.xlsx"` |

## 九、和简历的关系

仓库已推上去，简历里可以写「GitHub / 在线演示」了（在线试用链接等扣子发布后用 `python scripts/set_link.py --site <链接>` 填）。

三点价值：

1. **commit 历史本身就是证据**：40+ 条按模块分开的提交，比「一次性上传所有文件」可信得多；
2. **Actions 会跑自测**：`Actions` 标签里 selftest 通过（Py3.8 on ubuntu-22.04 / Py3.11 on ubuntu-latest 两档），等于给「我做了回归评测」这句话盖了个可验证的章；
3. **SSH + 代理两条通道**：面试时被问「GitHub 上不去怎么办」，能答出具体是哪个 IP 被 reset、怎么换 443，比只说「我用代理」实在。

> 改写作者之前打了本地标签 `backup-pre-author-rewrite`（指向改写前的 `18896a8`）。
> 确认远端没问题后可以删：`git tag -d backup-pre-author-rewrite`。
