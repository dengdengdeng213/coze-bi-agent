# Git 与 GitHub 使用说明

> 状态：Git 已安装并配置完成，SSH 密钥已生成。**只剩一步需要你点鼠标：把公钥贴到 GitHub。**
> 全程不需要管理员权限，不需要 PAT，不需要 GitHub Desktop。

---

## 一、这台机器上装了什么

| 组件 | 位置 / 版本 | 用途 |
|---|---|---|
| Git | `D:\软件\Git`，2.56.1.windows.1 | 主程序，已在系统 PATH 里 |
| Git Bash | `D:\软件\Git\git-bash.exe` | 需要 `bash` 时用（一般用不到） |
| Git Credential Manager | `ucrt64\bin\git-credential-manager.exe` | HTTPS 方式时的浏览器登录（备选路线） |
| Git LFS | `ucrt64\bin\git-lfs.exe` | 以后要传数据集/大文件时用 |
| OpenSSH | `D:\软件\Git\usr\bin\ssh.exe` | SSH 连接 GitHub |
| SSH 密钥 | `C:\Users\dengdengdeng111\.ssh\id_ed25519`（ed25519，无口令） | 免密推送 |
| 公钥 | 同目录 `id_ed25519.pub` | 需要贴到 GitHub（已复制到剪贴板一次） |

> 之前尝试用 winget 装 Git 失败（`InternetOpenUrl() failed`，GitHub 下载被挡），
> 实际这台机器上 `D:\软件\Git` 已经装好了 Git 2.56.1 —— 只是当时那个终端的 PATH 是旧的，所以 `git` 命令找不到。
> 现在的解决方式是：不用重装，直接把 `D:\软件\Git\cmd` 保留在 PATH，新开终端即可用。

## 二、已经替你配好的全局设置

```ini
[user]
    name = 邓斐
    email = dengdengdeng111@users.noreply.github.com
[core]
    quotepath = false          # git status 里中文文件名正常显示，而不是 \344\270\255
    editor = notepad           # 避免误入 vim 出不来
[init]
    defaultBranch = main       # 新仓库默认分支叫 main，与 GitHub 一致
[pull]
    rebase = false
[credential]
    helper = manager           # 走 HTTPS 时自动弹浏览器登录
```

改身份（例如换成你的 GitHub 用户名）：

```bash
git config --global user.name  "你的GitHub用户名"
git config --global user.email "你的邮箱或GitHub noreply"
```

`~/.ssh/config` 已写入：

```
Host github.com
  HostName github.com
  User git
  IdentityFile C:/Users/dengdengdeng111/.ssh/id_ed25519
  IdentitiesOnly yes
  ServerAliveInterval 30
```

连通性已验证：`github.com:22`、`https://github.com`、`api.github.com` 都可达。

---

## 三、唯一需要你做的：把公钥贴到 GitHub（30 秒）

公钥内容（如果剪贴板被覆盖了，用下面的命令再看一次）：

```
ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAILZQD+aPyhJgpOjMhF2V/o5vZ/8h1OmKYgSZX6rQV/Q8 dengdengdeng111@users.noreply.github.com
```

步骤：
1. 打开 <https://github.com/settings/ssh/new>
2. **Title**：随便写，例如 `laptop`
3. **Key**：直接 `Ctrl + V`（内容已在剪贴板）
4. 点 **Add SSH key**

验证（成功会打印 `Hi <你的用户名>! You've successfully authenticated...`）：

```powershell
ssh -T git@github.com
```

> 注意：`ssh -T` 的退出码是 1，这是正常的 —— GitHub 不提供 shell，所以它关掉连接。
> 只要出现 `Hi xxx!` 就说明授权成功。

---

## 四、把仓库推上去

### 方式 A：用脚本（推荐）

```powershell
cd C:\Users\dengdengdeng111\Desktop\coze-bi-agent
powershell -ExecutionPolicy Bypass -File scripts\github_setup.ps1
```

脚本会依次做：配身份 → 确认分支是 `main` → 检查 SSH 授权（没授权就复制公钥并打开网页等你）→ 加远端 → 打开新建仓库页面 → `git push -u origin main`。

**建仓库时注意**：名字必须是 `coze-bi-agent`，选 **Public**（简历要能点开），**不要**勾 Add README / .gitignore / license —— 本地已有内容，勾了会冲突。

### 方式 B：手动三条命令

```powershell
cd C:\Users\dengdengdeng111\Desktop\coze-bi-agent
git remote add origin git@github.com:<你的用户名>/coze-bi-agent.git
git push -u origin main
```

如果作者信息要改（提交已经写好、还没推送，改写是安全的）：

```powershell
powershell -ExecutionPolicy Bypass -File scripts\github_setup.ps1 -GitHubUser 你的用户名 -RewriteAuthor
```

---

## 五、备选：HTTPS 路线（不想用 SSH 时）

这台机器装了 Git Credential Manager，走 HTTPS 会**弹浏览器授权**，不用手动建 PAT：

```powershell
git remote set-url origin https://github.com/<用户名>/coze-bi-agent.git
git push -u origin main      # 首次会弹 GCM 窗口 → Sign in with browser
```

凭据会存进 Windows 凭据管理器，之后不再问。

> 如果 GCM 弹窗失败（老版本/无 .NET），退回到 PAT：
> GitHub → Settings → Developer settings → Personal access tokens → Tokens (classic) → 勾 `repo` → 生成后当密码用，用户名填你的 GitHub 用户名。

---

## 六、日常命令速查

```bash
git status                     # 现在改了哪些文件
git diff                       # 看具体改动
git add <文件>                 # 暂存
git add -A                     # 全部暂存（含删除）
git commit -m "feat: xxx"      # 提交
git push                       # 推到 GitHub（首次之后不用再加 -u）
git pull                       # 拉取（多人协作/在网页上改过 README 时）
git log --oneline -10          # 最近 10 条提交
git checkout -- <文件>          # 丢弃未提交的改动
git restore --staged <文件>     # 撤销 git add
```

提交信息建议按本仓库既有风格：`feat(nodes): …` / `fix(eval): …` / `docs: …` / `chore: …`。

---

## 七、常踩的坑

| 现象 | 原因 | 处理 |
|---|---|---|
| `git: command not found` | 终端是安装前打开的，PATH 是旧的 | 关掉重开终端；VS Code 要重启 |
| `Permission denied (publickey)` | 公钥没贴到 GitHub，或贴错账号 | `ssh -T git@github.com` 自查；重新贴 key |
| `Host key verification failed` | 首次连接未信任主机 | `ssh-keyscan github.com >> ~/.ssh/known_hosts` |
| `fatal: remote origin already exists` | 已加过远端 | `git remote set-url origin <新地址>` |
| `error: failed to push some refs (fetch first)` | 远端有本地没有的提交（建仓库时勾了 README） | `git pull --rebase origin main` 后再 push，或删掉远端重建空仓库 |
| `dubious ownership` | 仓库目录属主与当前用户不一致 | `git config --global --add safe.directory <仓库路径>` |
| 文件名显示 `\344\270\255` | `core.quotepath=true` | 已设为 `false`；老仓库可 `git config core.quotepath false` |
| `LF will be replaced by CRLF` | Windows 换行转换 | 无害警告；如要关闭：`git config --global core.autocrlf false` |
| 推送卡住/超时 | 网络到 GitHub 不稳 | 重试；或改用 HTTPS 走 443；长期可配代理 |
| 大文件被拒（100MB） | GitHub 单文件上限 | 用 LFS：`git lfs track "*.xlsx"` |

---

## 八、和简历的关系

仓库推上去之后，简历里才敢写「GitHub / 在线演示」。
另外两点价值：

1. **commit 历史本身就是证据**：10 条按模块分开的提交，比「一次性上传所有文件」可信得多；
2. **Actions 会跑自测**：`Actions` 标签里 selftest 通过，等于给「我做了回归评测」这句话盖了个可验证的章。
