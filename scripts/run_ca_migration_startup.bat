@echo off
REM DailyPoints Current Affairs (@dpcurrrentaffairs)
REM Automated startup migration: carries forward 2026 Weekly & Monthly Current Affairs
REM followed by 2026 Brain Teasers (2 per boot to protect live Daily/Weekly/BT headroom)
REM and automatically disables the scheduled task once all 2026 items finish.

set PATH=%PATH%;C:\Program Files\Git\cmd
cd /d "%~dp0.."

for /f "tokens=*" %%i in ('powershell -NoProfile -Command "Get-Date -Format 'yyyy-MM-dd'"') do set LOG_DATE=%%i
if not exist "logs\%LOG_DATE%" mkdir "logs\%LOG_DATE%"

echo [%DATE% %TIME%] Startup migration waiting 30s for network readiness... >> "logs\%LOG_DATE%\ca_migration_startup.log"
timeout /t 30 /nobreak >nul

echo [%DATE% %TIME%] Starting automated 2026 Weekly/Monthly + Brain Teaser migration (limit=2)... >> "logs\%LOG_DATE%\ca_migration_startup.log"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" scripts\migrate_ca_to_new_channel.py --execute --type weekly_monthly_bt --year 2026 --limit 2 --privatize-source --order newest --auto-disable-task "PulseVectorCAMigrationStartup" >> "logs\%LOG_DATE%\ca_migration_startup.log" 2>&1
    ".venv\Scripts\python.exe" scripts\cleanup_pulse_vector_ca.py --privatize-ca-bt --delete-daily --limit 15 --execute >> "logs\%LOG_DATE%\ca_migration_startup.log" 2>&1
) else (
    python scripts\migrate_ca_to_new_channel.py --execute --type weekly_monthly_bt --year 2026 --limit 2 --privatize-source --order newest --auto-disable-task "PulseVectorCAMigrationStartup" >> "logs\%LOG_DATE%\ca_migration_startup.log" 2>&1
    python scripts\cleanup_pulse_vector_ca.py --privatize-ca-bt --delete-daily --limit 15 --execute >> "logs\%LOG_DATE%\ca_migration_startup.log" 2>&1
)

echo [%DATE% %TIME%] Startup migration batch finished (exit=%ERRORLEVEL%). >> "logs\%LOG_DATE%\ca_migration_startup.log"
