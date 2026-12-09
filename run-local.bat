@echo off
rem Nhay dup file nay de dung he thong, nap du lieu, thu luong dang ky va do tai.
chcp 65001 >nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-local.ps1" %*
echo.
pause
