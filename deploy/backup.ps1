<#
.SYNOPSIS
    Back up the relwatch database to a pg_dump custom-format file (.dump).

.EXAMPLE
    .\deploy\backup.ps1
    .\deploy\backup.ps1 -DatabaseUrl "postgresql://user:pass@ep-xxx.neon.tech/neondb?sslmode=require"

.NOTES
    pg_dump runs inside the postgres:17 container, so PostgreSQL does not have to be
    installed on Windows. The file is kept ASCII-only on purpose: Windows PowerShell 5.1
    reads scripts without a BOM in the legacy code page and would garble other text.
#>
param(
    [string]$DatabaseUrl = "postgresql://relwatch:relwatch@localhost:5433/relwatch",
    [string]$OutDir = "backups"
)
$ErrorActionPreference = "Stop"

# PostgreSQL tools do not understand the SQLAlchemy driver prefix.
$url = $DatabaseUrl -replace '^postgresql\+psycopg://', 'postgresql://'
# Inside a container "localhost" is the container itself; the host PC is host.docker.internal.
$url = $url -replace '@(localhost|127\.0\.0\.1):', '@host.docker.internal:'

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$dir = (Resolve-Path $OutDir).Path
$name = "relwatch-$(Get-Date -Format 'yyyyMMdd-HHmmss').dump"

docker run --rm -v "${dir}:/backups" postgres:17-alpine `
    pg_dump $url --format=custom --no-owner --no-acl --file="/backups/$name"
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed with exit code $LASTEXITCODE" }

$size = [math]::Round((Get-Item (Join-Path $dir $name)).Length / 1KB, 1)
Write-Host "Backup saved: $OutDir\$name ($size KB)"