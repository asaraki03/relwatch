<#
.SYNOPSIS
    Restore the relwatch database from a file created by backup.ps1.

.EXAMPLE
    .\deploy\restore.ps1 -File backups\relwatch-20261201-210000.dump
    .\deploy\restore.ps1 -File backups\x.dump -DatabaseUrl "postgresql://...neon.tech/neondb?sslmode=require"

.NOTES
    WARNING: existing tables in the target database are dropped and recreated from the backup.
    The restore runs in a single transaction: on any error the database stays as it was.
#>
param(
    [Parameter(Mandatory = $true)][string]$File,
    [string]$DatabaseUrl = "postgresql://relwatch:relwatch@localhost:5433/relwatch",
    [switch]$Force
)
$ErrorActionPreference = "Stop"

$url = $DatabaseUrl -replace '^postgresql\+psycopg://', 'postgresql://'
$url = $url -replace '@(localhost|127\.0\.0\.1):', '@host.docker.internal:'

$path = (Resolve-Path $File).Path
$dir = Split-Path $path -Parent
$leaf = Split-Path $path -Leaf

# Show only the host part of the URL, never the user name and password.
$target = ($url -split '@')[-1]
if (-not $Force) {
    $answer = Read-Host "Data in $target will be replaced with $leaf. Type yes to continue"
    if ($answer -ne "yes") { Write-Host "Cancelled."; exit 1 }
}

docker run --rm -v "${dir}:/backups" postgres:17-alpine `
    pg_restore --clean --if-exists --no-owner --no-acl --exit-on-error --single-transaction `
    --dbname=$url "/backups/$leaf"
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed with exit code $LASTEXITCODE" }

Write-Host "Database $target restored from $leaf."