<#
.SYNOPSIS
    把 coze-bi-agent 推到 GitHub：配身份 → 检查 SSH 授权 → 建远端 → 推送。

.DESCRIPTION
    这台机器上已经装好 Git for Windows 2.56.1（D:\软件\Git），并生成了 SSH 密钥
    （%USERPROFILE%\.ssh\id_ed25519）。唯一需要人工做的，是把公钥贴到 GitHub。

    本脚本会把该做的自动化步骤全部做完，在需要点鼠标的地方停下来提示你。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\github_setup.ps1
    powershell -ExecutionPolicy Bypass -File scripts\github_setup.ps1 -GitHubUser yourname
    powershell -ExecutionPolicy Bypass -File scripts\github_setup.ps1 -GitHubUser yourname -RewriteAuthor

.NOTES
    不传 -GitHubUser 会交互提问；邮箱默认用 GitHub 的 noreply 地址（不会泄露真实邮箱）。
#>
param(
    [string]$GitHubUser = "",
    [string]$Email = "",
    [switch]$RewriteAuthor,
    [ValidateSet("ssh", "https")]
    [string]$Mode = "ssh"
)

$ErrorActionPreference = "Stop"

function Info($m) { Write-Host "  $m" -ForegroundColor Gray }
function Ok($m)   { Write-Host "  [OK] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "找不到 git。请确认 D:\软件\Git\cmd 在 PATH 里，或重新打开一个终端。"
}

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
Info "仓库：$repo"

# ---------- 1. 身份 ----------
if (-not $GitHubUser) {
    $GitHubUser = Read-Host "输入你的 GitHub 用户名（不是邮箱）"
}
if (-not $GitHubUser) { throw "用户名不能为空" }
if (-not $Email) { $Email = "$GitHubUser@users.noreply.github.com" }

git config user.name  $GitHubUser
git config user.email $Email
Ok "本地身份：$GitHubUser <$Email>"

if ($RewriteAuthor) {
    Warn "正在把已有提交的作者改写成 $GitHubUser（会重写历史，仓库尚未推送，安全）"
    git rebase --root --exec "git commit --amend --no-edit --reset-author" | Out-Null
    Ok "提交作者已重写"
}

# ---------- 2. 分支名 ----------
$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") {
    git branch -M main
    Ok "分支 $branch → main"
}

# ---------- 3. 授权 ----------
function Test-GitHubSsh {
    try {
        $out = & ssh -T -o BatchMode=yes -o ConnectTimeout=10 git@github.com 2>&1 | Out-String
        return ($out -match "successfully authenticated" -or $out -match "^Hi ")
    } catch { return $false }
}

if ($Mode -eq "ssh") {
    Info "检查 GitHub SSH 授权…"
    if (-not (Test-GitHubSsh)) {
        $pubPath = Join-Path $env:USERPROFILE ".ssh\id_ed25519.pub"
        if (-not (Test-Path $pubPath)) {
            throw "找不到公钥 $pubPath。先生成：ssh-keygen -t ed25519 -f `"$env:USERPROFILE\.ssh\id_ed25519`" -N `"`""
        }
        $pub = (Get-Content $pubPath -Raw).Trim()
        Set-Clipboard -Value $pub
        Write-Host ""
        Write-Host "  你的公钥（已复制到剪贴板）:" -ForegroundColor Cyan
        Write-Host "  $pub" -ForegroundColor Cyan
        Write-Host ""
        Write-Host "  接下来 3 步，30 秒：" -ForegroundColor Yellow
        Write-Host "   1) 浏览器会打开 GitHub 的 Add new SSH key 页面"
        Write-Host "   2) Title 随便写（例如 laptop），Key 直接 Ctrl+V 粘贴"
        Write-Host "   3) 点 Add SSH key"
        Start-Process "https://github.com/settings/ssh/new"
        Read-Host "  完成后按回车，我会重新验证"

        if (-not (Test-GitHubSsh)) {
            Warn "仍未通过。常见原因：没点 Add、复制时少了开头 3 个字符、或用错了账号。"
            Warn "也可以改用 HTTPS 模式（浏览器登录，不用 SSH）："
            Warn "  powershell -ExecutionPolicy Bypass -File scripts\github_setup.ps1 -Mode https -GitHubUser $GitHubUser"
            throw "SSH 授权未完成，已停止。"
        }
    }
    Ok "SSH 授权通过"
} else {
    Warn "使用 HTTPS 模式：首次 push 会弹出 Git Credential Manager 的浏览器登录窗口"
    Warn "如果窗口没弹出，说明账号已缓存或 GCM 不可用，按提示输入用户名 + PAT 即可"
}

# ---------- 4. 远端 ----------
$remoteUrl = if ($Mode -eq "ssh") { "git@github.com:$GitHubUser/coze-bi-agent.git" } `
             else { "https://github.com/$GitHubUser/coze-bi-agent.git" }
$remote = ""
try { $remote = (git remote get-url origin 2>$null) } catch { $remote = "" }
if (-not $remote) {
    git remote add origin $remoteUrl
    Ok "已添加 origin：$remoteUrl"
} else {
    Info "origin 已存在：$remote"
}

Write-Host ""
Write-Host "  还差一步：在 GitHub 上创建空仓库" -ForegroundColor Yellow
Write-Host "   1) 浏览器会打开新建仓库页面，仓库名必须是 coze-bi-agent"
Write-Host "   2) 可见性选 Public（简历要能点开）"
Write-Host "   3) 不要勾 Add README / .gitignore / license（会与本地冲突）"
Start-Process "https://github.com/new?name=coze-bi-agent&visibility=public"
Read-Host "  创建完成后按回车，开始推送"

# ---------- 5. 推送 ----------
git push -u origin main
if ($LASTEXITCODE -ne 0) {
    Warn "推送失败。把上面最后 3 行报错发我。"
    Warn "常见：仓库名不一致 / 仓库非空 / SSH 用了别的账号。"
    exit 1
}
Ok "推送完成：https://github.com/$GitHubUser/coze-bi-agent"
Write-Host ""
Info "下一步：打开仓库 → Actions 标签，应能看到 selftest 正在跑或已通过。"
