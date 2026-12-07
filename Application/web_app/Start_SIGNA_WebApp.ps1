$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot '..\..\backend\web_app\Start_SIGNA_WebApp.ps1') @args
