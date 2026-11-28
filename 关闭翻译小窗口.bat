@echo off
setlocal
rem Stop only the mini webui (port 7860). Ollama is left running.
powershell -NoProfile -Command "$p = Get-NetTCPConnection -LocalPort 7860 -State Listen -ErrorAction SilentlyContinue; if ($p) { $ids = $p.OwningProcess | Sort-Object -Unique; foreach ($id in $ids) { try { Stop-Process -Id $id -Force -ErrorAction Stop; Write-Output ('Stopped ' + $id) } catch {} } } else { Write-Output 'Not running.' }"
ping -n 3 127.0.0.1 >nul
