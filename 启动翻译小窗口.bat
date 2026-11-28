@echo off
setlocal
rem ============================================================
rem  stream-translator-gpt-mini launcher
rem  Ensures Ollama (11434) and mini webui (7860) are running,
rem  then opens the page. ASCII-only for cmd compatibility.
rem ============================================================

set "PROJECT=D:\stream-translator-gpt-main"
set "OLLAMA=C:\Users\25448\AppData\Local\Programs\Ollama\ollama.exe"
set "MINIEXE=C:\Users\25448\AppData\Local\Packages\PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0\LocalCache\local-packages\Python312\Scripts\stream-translator-gpt-mini.exe"
set "LOG=%PROJECT%\mini_service.log"
set "PYTHONUNBUFFERED=1"

rem --- 1) Ollama check (port 11434) ---
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; $ok=$false; try{$c.Connect('127.0.0.1',11434); $ok=$true}catch{}finally{$c.Close()}; exit [int](-not $ok)"
if errorlevel 1 (
    if exist "%OLLAMA%" start "Ollama" /min "%OLLAMA%" serve
)

rem --- 2) mini webui check (port 7860) ---
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; $ok=$false; try{$c.Connect('127.0.0.1',7860); $ok=$true}catch{}finally{$c.Close()}; exit [int](-not $ok)"
rem Service output goes to a log file. A console window (or unread pipe) can
rem block print() calls and freeze the app in "initializing", so never attach
rem stdout to a console here.
if errorlevel 1 (
    if exist "%MINIEXE%" (
        start "MiniTranslator" /min cmd /c ""%MINIEXE%" --no-browser --server-port 7860 >> "%LOG%" 2>&1"
    ) else (
        start "MiniTranslator" /min cmd /c "cd /d %PROJECT% && python -u -m webui.mini_webui --no-browser --server-port 7860 >> "%LOG%" 2>&1"
    )
)

rem --- 3) wait for the webui, then open the page ---
powershell -NoProfile -Command "for($i=0; $i -lt 30; $i++){ $c=New-Object Net.Sockets.TcpClient; try{ $c.Connect('127.0.0.1',7860); $c.Close(); exit 0 }catch{}; Start-Sleep -Milliseconds 500 }; exit 1"
start "" "http://127.0.0.1:7860/"
ping -n 4 127.0.0.1 >nul
