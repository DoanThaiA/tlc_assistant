@echo off
rem Chay ban demo voi cong ty mau: bam dup file nay. Du lieu rieng o data\demo.db, khong dung toi du lieu that.
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\email-report-mcp.exe" (
  ".venv\Scripts\email-report-mcp.exe" demo --open %*
) else (
  uv run email-report-mcp demo --open %*
)
pause
