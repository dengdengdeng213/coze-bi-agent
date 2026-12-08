<#
.SYNOPSIS
    [已废弃] 旧的 GitHub 推送脚本，现在只做转发。

.DESCRIPTION
    2026-12-08 仓库已上线，真实链路是「HTTPS + Git Credential Manager 令牌 + 系统代理」，
    新脚本：scripts/github_push.ps1（自动建仓库、自动探测代理、自动取令牌）。

    这个文件保留只为兼容老的调用方式：
      * push-to-github.cmd 已改为直接调用 github_push.ps1
      * 旧的 -Mode ssh / -RewriteAuthor 参数不再生效（SSH 公钥没注册，作者已统一改写完）

    → 请用：powershell -ExecutionPolicy Bypass -File scripts\github_push.ps1
#>
param(
    [string]$GitHubUser = "",
    [string]$Email = "",
    [switch]$RewriteAuthor,
    [string]$Mode = ""
)

Write-Host "  [!] github_setup.ps1 已废弃，转发到 github_push.ps1" -ForegroundColor Yellow
if ($Mode -eq "ssh") {
    Write-Host "  [!] -Mode ssh 不再使用：这台机器现在走 HTTPS + 代理（github.com:443 直连被 reset）" -ForegroundColor Yellow
}

$target = Join-Path $PSScriptRoot "github_push.ps1"
$fwd = @{}
if ($GitHubUser) { $fwd.GitHubUser = $GitHubUser }
& $target @fwd
exit $LASTEXITCODE
