@echo off
chcp 65001 >nul
title 推送到 GitHub
echo ============================================
echo  coze-bi-agent  ->  github.com/dengdengdeng213/coze-bi-agent
echo  HTTPS + 凭据管理器令牌 + 系统代理（自动探测）
echo ============================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\github_push.ps1" %*
echo.
echo 脚本已结束。若上方有报错，把最后 3 行发给我。
pause
