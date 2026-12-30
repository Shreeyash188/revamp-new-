# start-db.ps1 - start the local PostgreSQL 17 server for ReVAMP.
#
# Why this exists:
#   The Windows service "postgresql-x64-17" is installed with StartType=Manual,
#   so it does NOT come back after a reboot. Starting that service requires an
#   elevated shell, and without it ReVAMP logs:
#
#       ERROR - Database connection failed: [Errno 10061] Connect call failed ('127.0.0.1', 5432)
#       WARNING - [FALLBACK] Using persistent JSON memory store
#
#   ...then every repository/scan action fails with 401 "Authentication required",
#   because the GitHub callback can no longer store a real user_id.
#
#   This account has FullControl on the data directory, so pg_ctl can run the
#   server directly - no administrator rights needed.
#
# Usage:  powershell -ExecutionPolicy Bypass -File .\start-db.ps1
#
# NOTE: keep this file ASCII-only. Windows PowerShell 5.1 reads .ps1 as cp1252,
# and the trailing byte of characters like an em dash decodes to a smart quote,
# which breaks string parsing.

$ErrorActionPreference = "Stop"

$pgBin = "C:\Program Files\PostgreSQL\17\bin"
$data  = "C:\Program Files\PostgreSQL\17\data"
$log   = Join-Path $env:TEMP "revamp-postgres.log"

if (-not (Test-Path (Join-Path $pgBin "pg_ctl.exe"))) {
    Write-Host "pg_ctl.exe not found in $pgBin - adjust pgBin at the top of this script." -ForegroundColor Red
    exit 1
}

$listening = (Test-NetConnection -ComputerName 127.0.0.1 -Port 5432 -WarningAction SilentlyContinue).TcpTestSucceeded
if ($listening) {
    Write-Host "PostgreSQL is already listening on 127.0.0.1:5432." -ForegroundColor Green
    exit 0
}

Write-Host "Starting PostgreSQL from $data ..."
& (Join-Path $pgBin "pg_ctl.exe") start -D $data -l $log -w -t 60

if ($LASTEXITCODE -ne 0) {
    Write-Host "pg_ctl failed (exit $LASTEXITCODE). See log: $log" -ForegroundColor Red
    exit $LASTEXITCODE
}

Write-Host "PostgreSQL started. Log: $log" -ForegroundColor Green
Write-Host "Restart the backend now so it picks up the connection." -ForegroundColor Yellow
