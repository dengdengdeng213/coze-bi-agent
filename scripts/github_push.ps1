<#
.SYNOPSIS
    一条命令把本地仓库推到 GitHub（自动处理代理、凭据、远端、空仓库创建）。

.DESCRIPTION
    这台机器上的实测网络情况（2026-12-08 验证）：

      * https://github.com 直连          -> 被 reset（000 / Connection reset），git 走 HTTPS 直连必失败
      * https://api.github.com 直连      -> 可用
      * 本机系统代理 127.0.0.1:7897      -> 通（Clash 类），GitHub 全程可用
      * github.com:22 / ssh.github.com:443 -> TCP 通，但公钥没注册到账号前是 Permission denied

    所以默认走：HTTPS + Git Credential Manager 已存的 OAuth 令牌 + 系统代理。
    令牌从凭据管理器取（git credential fill），不落盘、不打印全文。

    仓库不存在时，脚本用同一个令牌调 API 建一个 Public 空仓库，再用 git push 推上去。

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1 -Proxy http://127.0.0.1:7897
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1 -NoProxy      # 直连（一般会失败）
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1 -RepoName other-name

.NOTES
    首次使用前：浏览器登录过一次 GitHub（GCM 已存凭据）。
    想改用 SSH：把 ~/.ssh/id_ed25519.pub 贴到 https://github.com/settings/ssh/new，
    再 git remote set-url origin git@github.com:<user>/<repo>.git
#>
param(
    [string]$GitHubUser = "dengdengdeng213",
    [string]$RepoName = "coze-bi-agent",
    [string]$Proxy = "",
    [switch]$NoProxy
)

$ErrorActionPreference = "Stop"

function Info($m) { Write-Host "  $m" -ForegroundColor Gray }
function Ok($m)   { Write-Host "  [OK] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }

# ---------- 0. git ----------
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    $env:Path = "D:\软件\Git\cmd;D:\软件\Git\usr\bin;$env:Path"
}
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw "找不到 git。确认 D:\软件\Git\cmd 在 PATH 里，或重开终端。"
}

$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo
Info "仓库：$repo"

# ---------- 1. 身份 ----------
$email = git config user.email
if (-not $email) { throw "本地没配 user.email。先跑 git config user.email <邮箱>" }
Info "提交身份：$(git config user.name) <$email>"

# ---------- 2. 凭据（GCM 里已存的令牌）----------
$raw = ("protocol=https`nhost=github.com`n`n" | git credential fill 2>&1 | Out-String)
$user = (($raw -split "`r?`n") | Where-Object { $_ -like 'username=*' }) -replace '^username=', ''
$tok  = (($raw -split "`r?`n") | Where-Object { $_ -like 'password=*' }) -replace '^password=', ''
if (-not $tok) {
    throw "凭据管理器里没有 github.com 的令牌。先任意做一次 HTTPS 操作并在浏览器里登录，或改用 SSH。"
}
if ($user -and $user -ne $GitHubUser) { Warn "凭据里的账号是 $user，与参数 $GitHubUser 不一致，按凭据为准"; $GitHubUser = $user }
Ok "凭据账号：$GitHubUser （令牌长度 $($tok.Length)）"

# ---------- 3. 代理 ----------
if (-not $NoProxy -and -not $Proxy) {
    $reg = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction SilentlyContinue
    if ($reg.ProxyEnable -eq 1 -and $reg.ProxyServer) { $Proxy = "http://$($reg.ProxyServer)" }
}
if ($NoProxy) { $Proxy = "" }

$useProxy = $false
if ($Proxy) {
    $code = & curl.exe -s -o NUL -x $Proxy -w "%{http_code}" --max-time 20 https://github.com 2>$null
    if ($code -eq "200") { $useProxy = $true; Ok "代理可用：$Proxy" }
    else { Warn "代理 $Proxy 打不开 github.com（code=$code），改试直连" }
}
if (-not $useProxy) {
    $code = & curl.exe -s -o NUL --max-time 15 https://github.com 2>$null
    if ($code -eq "200") { Ok "直连 github.com 可用" }
    else { throw "github.com 直连与代理都不可用（直连 code=$code）。确认代理软件在跑，或显式传 -Proxy http://127.0.0.1:7897" }
}

# ---------- 4. 仓库是否存在（API 直连，不行再走代理）----------
$api = "https://api.github.com/repos/$GitHubUser/$RepoName"
$hdr = @("-H", "Authorization: token $tok", "-H", "User-Agent: dsh", "-H", "Accept: application/vnd.github+json")
function Get-ApiCode($url) {
    $a = @("-s", "-o", "NUL", "-w", "%{http_code}", "--max-time", "25") + $hdr + @($url)
    if ($useProxy) { $a = @("-x", $Proxy) + $a }
    return (& curl.exe @a 2>$null)
}

$code = Get-ApiCode $api
if ($code -eq "000" -and $useProxy) { $useProxy = $false; $code = Get-ApiCode $api }   # 代理不通 api 时退回直连
if ($code -eq "200") {
    Ok "远端仓库已存在：$GitHubUser/$RepoName"
} elseif ($code -eq "404") {
    Warn "远端还没有 $RepoName，正在用令牌创建一个 Public 空仓库…"
    $bodyFile = Join-Path $env:TEMP ("ghrepo_" + [guid]::NewGuid().ToString("N") + ".json")
    $desc = "AI 经营数据分析 Agent：Coze 单 Agent + 3 条工作流 + 共享执行层（23 节点 / 9 复用）+ 13 用例回归"
    $body = @{ name = $RepoName; description = $desc; private = $false; has_issues = $true; has_wiki = $false; auto_init = $false } | ConvertTo-Json -Compress
    [System.IO.File]::WriteAllText($bodyFile, $body, (New-Object System.Text.UTF8Encoding($false)))
    $a = @("-s", "-X", "POST", "-H", "Content-Type: application/json", "--data-binary", "@$bodyFile", "-w", "%{http_code}") + $hdr + @("https://api.github.com/user/repos")
    $res = & curl.exe @a 2>$null
    Remove-Item $bodyFile -ErrorAction SilentlyContinue
    if ($res -ne "201") { throw "建仓库失败（HTTP $res）。常见原因：令牌没有 repo 权限。" }
    Ok "已创建：https://github.com/$GitHubUser/$RepoName"
} else {
    throw "查仓库状态失败（HTTP $code）。"
}

# ---------- 5. 远端与代理写进仓库本地配置 ----------
$url = "https://github.com/$GitHubUser/$RepoName.git"
$cur = (git remote get-url origin 2>$null)
if (-not $cur) { git remote add origin $url; Ok "已添加 origin：$url" }
elseif ($cur -ne $url) { git remote set-url origin $url; Ok "origin 已改指：$url" }
else { Info "origin 已是 $url" }

if ($useProxy) { git config --local "http.https://github.com.proxy" $Proxy; Ok "已写入本地配置 http.https://github.com.proxy = $Proxy" }
else { git config --local --unset "http.https://github.com.proxy" 2>$null }

# ---------- 6. 推送 ----------
$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") { git branch -M main; $branch = "main" }
if ($useProxy) { $env:HTTPS_PROXY = $Proxy; $env:HTTP_PROXY = $Proxy }
$env:GIT_TERMINAL_PROMPT = "0"

Info "推送 $branch → origin"
git push -u origin $branch
if ($LASTEXITCODE -ne 0) {
    Warn "推送失败。看最后 3 行报错；常见：远端非空需先 pull / 令牌无 repo 权限 / 代理失效。"
    exit 1
}
Ok "推送完成：https://github.com/$GitHubUser/$RepoName"
Write-Host ""
Info "下一步：打开仓库 → Actions，应看到 selftest 在跑，两个 Python 版本都要绿。"
