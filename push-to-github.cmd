@echo off
chcp 65001 >nul
title 推送到 GitHub
echo ============================================
echo  coze-bi-agent  ->  GitHub
echo ============================================
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\github_setup.ps1" %*
echo.
echo 脚本已结束。若上方提示推送到某分支的主提交失败，请把报错发给我。
pause
