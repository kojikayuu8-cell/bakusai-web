@echo off
REM Windows: ローカル nippori-heaven を開く（py 優先、ポート自動回避）
setlocal EnableExtensions
cd /d "%~dp0.."

if not exist "docs\index.html" (
  echo docs\index.html がありません。フォルダが古い／壊れています。
  echo GitHub から最新 ZIP を入れ直してください。
  pause
  exit /b 1
)

set "PY="
where py >nul 2>&1 && set "PY=py"
if not defined PY (
  where python >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo Python が見つかりません。
  echo https://www.python.org/downloads/ から入れて、
  echo Add python.exe to PATH にチェックを入れてください。
  pause
  exit /b 1
)

REM 8765 は Windows で塞がれることがあるので候補を順に試す
set PORT=
for %%P in (8000 5500 8765 8080) do (
  if not defined PORT (
    powershell -NoProfile -Command "try { $l=[System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback,%%P); $l.Start(); $l.Stop(); exit 0 } catch { exit 1 }" >nul 2>&1
    if not errorlevel 1 set PORT=%%P
  )
)
if not defined PORT set PORT=8000

set "URL=http://127.0.0.1:%PORT%/"
echo 起動中... %PY%  port=%PORT%

start "nippori-heaven-local" /min cmd /c "%PY% -m http.server %PORT% --directory docs"
timeout /t 2 /nobreak >nul

start "" "%URL%"
echo.
echo nippori-heaven: %URL%
echo 在籍一覧: %URL%staff.html
echo 止めるときは「nippori-heaven-local」の黒い画面を閉じてください。
echo.
pause
