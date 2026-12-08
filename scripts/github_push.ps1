<#
.SYNOPSIS
    一条命令把本地仓库推到 GitHub。默认自动选通道：SSH（公钥已注册）或 HTTPS（令牌 + 代理）。

.DESCRIPTION
    这台机器的实测网络（2026-12-08 验证）：

      * SSH  git@github.com     -> 公钥已注册，认证通过；但 22 端口部分 IP 会被 reset
      * SSH  ssh.github.com:443 -> 稳定，~/.ssh/config 里已把 github.com 映射到这里
      * HTTPS github.com        -> 直连被 reset，必须走系统代理 127.0.0.1:7897
      * api.github.com          -> 直连可用（走代理反而 403，出口 IP 被限流）

    通道选择：
      -Mode auto  （默认）origin 是 git@... 或 ssh:// 就走 SSH，否则走 HTTPS
      -Mode ssh   强制 SSH（推送前会 ssh -T 自检，失败给出贴公钥指引）
      -Mode https 强制 HTTPS（令牌从凭据管理器取；远端仓库不存在时用 API 自动建）

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1 -Mode https
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1 -Proxy http://127.0.0.1:7897
    powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1 -NoProxy -Mode https
#>
param(
    [string]$GitHubUser = "dengdengdeng213",
    [string]$RepoName = "coze-bi-agent",
    [ValidateSet("auto", "ssh", "https")]
    [string]$Mode = "auto",
    [string]$Proxy = "",
    [switch]$NoProxy
)

# PS 5.1 会把原生命令（git/ssh/curl）写到 stderr 的正常信息（git push 的进度、
# ssh -T 的 Hi ... 欢迎语）当成错误记录：EAP=Stop 会直接终止脚本，EAP=Continue 会刷一片红。
# 所以统一用 SilentlyContinue，失败一律靠 $LASTEXITCODE 判断 + throw 主动抛。
$ErrorActionPreference = "SilentlyContinue"

function Info($m) { Write-Host "  $m" -ForegroundColor Gray }
function Ok($m)   { Write-Host "  [OK] $m" -ForegroundColor Green }
function Warn($m) { Write-Host "  [!] $m" -ForegroundColor Yellow }

# 跑原生命令并把 stdout+stderr 合成字符串返回，不受 EAP 影响
function Native($exe, [string[]]$argv) {
    $prev = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    try { $out = & $exe @argv 2>&1 | Out-String } finally { $ErrorActionPreference = $prev }
    return $out
}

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

$email = git config user.email
if (-not $email) { throw "本地没配 user.email。先跑 git config user.email <邮箱>" }
Info "提交身份：$(git config user.name) <$email>"

# ---------- 1. 选通道 ----------
$origin = (git remote get-url origin 2>$null)
$isSshUrl = $origin -and ($origin -match '^(git@|ssh://)')
if ($Mode -eq "auto") {
    if ($isSshUrl) { $Mode = "ssh" } else { $Mode = "https" }
}
if ($origin) { Info "当前 origin：$origin" } else { Info "当前没有 origin" }
Info "推送通道：$Mode"

$branch = (git rev-parse --abbrev-ref HEAD).Trim()
if ($branch -ne "main") { git branch -M main; $branch = "main"; Ok "分支已改名 main" }

$env:GIT_TERMINAL_PROMPT = "0"

# ================= SSH =================
if ($Mode -eq "ssh") {
    Info "检查 SSH 授权（ssh -T，走 ~/.ssh/config 里映射的 ssh.github.com:443）…"
    # 走 cmd 合并 stderr 到 stdout：PS5.1 的 2>&1 会把它变成 ErrorRecord，
# 在 EAP=SilentlyContinue 下会被整条丢掉，探测就永远失败。
    $probe = (& cmd.exe /c "ssh -T -o BatchMode=yes -o ConnectTimeout=15 git@github.com 2>&1") -join "`n"
    if ($probe -notmatch "Hi ") {
        $pubPath = Join-Path $env:USERPROFILE ".ssh\id_ed25519.pub"
        if (Test-Path $pubPath) { Set-Clipboard -Value (Get-Content $pubPath -Raw).Trim() }
        Warn "SSH 未通过。把公钥贴到 https://github.com/settings/ssh/new（已复制到剪贴板）："
        Warn "  $(Get-Content $pubPath -Raw -ErrorAction SilentlyContinue)"
        Warn "或者直接用 HTTPS：-Mode https"
        throw "SSH 授权失败，已停止。"
    }
    Ok "SSH 授权通过：$($probe.Trim())"

    $url = "git@github.com:$GitHubUser/$RepoName.git"
    if ($origin -ne $url) { git remote set-url origin $url 2>$null; if ($LASTEXITCODE -ne 0) { git remote add origin $url }; Ok "origin 已设为 $url" }

    Info "推送 $branch → origin（SSH）"
    git push -u origin $branch
    if ($LASTEXITCODE -ne 0) {
        Warn "SSH 推送失败。常见：远端仓库还没建（用 -Mode https 会自动建）/ 网络被 reset（再试一次即可）。"
        exit 1
    }
    Ok "推送完成：https://github.com/$GitHubUser/$RepoName"
    exit 0
}

# ================= HTTPS =================
$raw = ("protocol=https`nhost=github.com`n`n" | git credential fill 2>&1 | Out-String)
$user = (($raw -split "`r?`n") | Where-Object { $_ -like 'username=*' }) -replace '^username=', ''
$tok  = (($raw -split "`r?`n") | Where-Object { $_ -like 'password=*' }) -replace '^password=', ''
if (-not $tok) {
    throw "凭据管理器里没有 github.com 的令牌。改用 -Mode ssh（公钥已注册），或先浏览器登录一次。"
}
if ($user -and $user -ne $GitHubUser) { Warn "凭据里的账号是 $user，按凭据为准"; $GitHubUser = $user }
Ok "凭据账号：$GitHubUser （令牌长度 $($tok.Length)）"

if (-not $NoProxy -and -not $Proxy) {
    $reg = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction SilentlyContinue
    if ($reg.ProxyEnable -eq 1 -and $reg.ProxyServer) { $Proxy = "http://$($reg.ProxyServer)" }
}
if ($NoProxy) { $Proxy = "" }

$useProxy = $false
if ($Proxy) {
    $code = & curl.exe -s -o NUL -x $Proxy -w "%{http_code}" --max-time 20 https://github.com 2>$null
    if ($code -eq "200") { $useProxy = $true; Ok "代理可用：$Proxy" } else { Warn "代理 $Proxy 打不开 github.com（code=$code），改试直连" }
}
if (-not $useProxy) {
    $code = & curl.exe -s -o NUL --max-time 15 https://github.com 2>$null
    if ($code -eq "200") { Ok "直连 github.com 可用" }
    else { throw "github.com 直连与代理都不可用（直连 code=$code）。确认代理软件在跑，或显式传 -Proxy http://127.0.0.1:7897" }
}

$api = "https://api.github.com/repos/$GitHubUser/$RepoName"
$hdr = @("-H", "Authorization: token $tok", "-H", "User-Agent: dsh", "-H", "Accept: application/vnd.github+json")
function Get-ApiCode($url) {
    $a = @("-s", "-o", "NUL", "-w", "%{http_code}", "--max-time", "25") + $hdr + @($url)
    if ($useProxy) { $a = @("-x", $Proxy) + $a }
    return (& curl.exe @a 2>$null)
}

$code = Get-ApiCode $api
if ($code -eq "000" -and $useProxy) { $useProxy = $false; $code = Get-ApiCode $api }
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

$url = "https://github.com/$GitHubUser/$RepoName.git"
if (-not $origin) { git remote add origin $url; Ok "已添加 origin：$url" }
elseif ($origin -ne $url) { git remote set-url origin $url; Ok "origin 已改指：$url" }
else { Info "origin 已是 $url" }

if ($useProxy) { git config --local "http.https://github.com.proxy" $Proxy; Ok "已写入本地配置 http.https://github.com.proxy = $Proxy" }
else { git config --local --unset "http.https://github.com.proxy" 2>$null }

if ($useProxy) { $env:HTTPS_PROXY = $Proxy; $env:HTTP_PROXY = $Proxy }
Info "推送 $branch → origin（HTTPS）"
git push -u origin $branch
if ($LASTEXITCODE -ne 0) {
    Warn "推送失败。看最后 3 行报错；常见：远端非空需先 pull / 令牌无 repo 权限 / 代理失效。"
    exit 1
}
Ok "推送完成：https://github.com/$GitHubUser/$RepoName"
