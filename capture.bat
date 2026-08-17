@echo off
setlocal enabledelayedexpansion
set "url=%*"
> "%~dp0redirect_captured.txt" echo !url!
