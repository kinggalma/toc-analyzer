@echo off
cd /d "%~dp0"
set STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
python run_streamlit.py > streamlit-bg.log 2>&1
pause
