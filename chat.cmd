@echo off
rem Mở app chat: bật container MCP (ads-mcp) nếu chưa chạy rồi chạy Streamlit tại http://localhost:8501.
rem Cách dùng: gõ `chat` trong cmd (hoặc `.\chat` trong PowerShell), hay bấm đúp file này. Tắt app: Ctrl+C.
chcp 65001 >nul
cd /d "%~dp0"

docker compose --profile chat up -d ads-mcp
if errorlevel 1 (
    echo.
    echo Không bật được container ads-mcp. Kiểm tra Docker Desktop đã chạy chưa rồi thử lại.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m streamlit run chat_app\app.py
