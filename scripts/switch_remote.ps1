<#
.SYNOPSIS
    一条命令把仓库推到任意远端（GitHub / Gitee / 自建 Git），自动判断用 SSH 还是 HTTPS。

.EXAMPLE
    # Gitee
    powershell -ExecutionPolicy Bypass -File scripts\switch_remote.ps1 -RemoteUrl https://gitee.com/你的空间/coze-bi-agent.git
    # GitHub
    powershell -ExecutionPolicy Bypass -File scripts\switch_remote.ps1 -RemoteUrl https://github.com/dengfei060221/coze-bi-agent.git
    # 只改远端不推送
    powershell -ExecutionPolicy Bypass -File scripts\switch_remote.ps1 -RemoteUrl <URL> -NoPush

.NOTES
    HTTPS 地址会调用 Git Credential Manager，第一次会弹浏览器登录（Gitee 用手机号+密码，GitHub 用账号密码/浏览器授权）。
    凭据会存进 Windows 凭据管理器，之后再推不用登录。
#>
param(
    [Parameter(Mandatory = $true)]
    [string]$RemoteUrl,
    [string]$Branch = "main",
    [switch]$NoPush
)

$ErrorActionPreference = "Stop"

function Info($m) { Write-Host "  $m" -ForegroundColor Gray }
function Ok($m)   { Write-Host "  [OK] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "找不到 git。新开一个终端，或确认 D:\软件\Git\cmd 在 PATH 里。"
}

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
Info "仓库：$repo"

# ---- 基本校验：别把地址写错白白折腾 ----
if ($RemoteUrl -notmatch '^(https?://|git@)') {
    throw "地址看起来不对：$RemoteUrl（应以 https:// 或 git@ 开头）"
}
if ($RemoteUrl -notmatch '\.git$') {
    $RemoteUrl = $RemoteUrl.TrimEnd('/') + ".git"
    Warn "地址补成：$RemoteUrl"
}

# ---- 先探一下这个仓库存不存在（不存在时 push 会报 404，提前说清楚）----
$host_ = ([uri]$RemoteUrl.Replace('git@', 'https://').Replace(':', '/')).Host
if ($RemoteUrl -match '^https?://') {
    $probe = $RemoteUrl -replace '\.git$', ''
    try {
        $code = (curl.exe -s -o NUL -w "%{http_code}" --max-time 15 $probe)
        if ($code -eq "404") {
            Warn "仓库还不在线（404）。先去网页建一个空仓库，别勾 README/gitignore："
            if ($host_ -match 'gitee') { Warn "  https://gitee.com/projects/new" }
            else { Warn "  https://github.com/new" }
            throw "远端仓库不存在，已停止（避免推半天失败）。"
        }
        Ok "远端可达（HTTP $code）"
    } catch {
        if ($_.Exception.Message -notmatch '已停止') { Warn "探测失败，直接尝试推送：$($_.Exception.Message)" }
        else { throw }
    }
}

# ---- 配远端 ----
$old = ""
try { $old = (git remote get-url origin 2>$null) } catch { $old = "" }
if ($old) {
    git remote set-url origin $RemoteUrl
    Ok "origin 已更新：$old → $RemoteUrl"
} else {
    git remote add origin $RemoteUrl
    Ok "origin 已添加：$RemoteUrl"
}

if ($NoPush) { Info "已指定 -NoPush，不推送"; exit 0 }

# ---- 推送 ----
Info "推送 $Branch 到 $RemoteUrl"
git push -u origin $Branch
if ($LASTEXITCODE -ne 0) {
    Warn "推送失败。常见原因："
    Warn "  1) 远端仓库不是空的（建仓库时勾了 README）→ 删掉重建，或先 git pull --rebase"
    Warn "  2) 账号密码/授权失败 → 清凭据后重试：cmdkey /delete:git:https://$host_"
    Warn "  3) 分支名不对 → 当前分支：$((git rev-parse --abbrev-ref HEAD).Trim())"
    exit 1
}
Ok "推送完成"
Info "打开仓库页面确认：18 条提交、Actions/流水线 能跑"
