$ErrorActionPreference = 'Stop'
& (Join-Path $PSScriptRoot '..\..\desktop\desktop_app\build_native.ps1') @args
