import os
import subprocess
import sys
from pathlib import Path

base_dir = Path(__file__).resolve().parent
os.chdir(base_dir)
os.environ.setdefault("STREAMLIT_BROWSER_GATHER_USAGE_STATS", "false")

cmd = [
    sys.executable,
    "-m",
    "streamlit",
    "run",
    "app.py",
    "--server.port",
    "8501",
    "--server.address",
    "0.0.0.0",
    "--server.headless",
    "true",
    "--browser.gatherUsageStats",
    "false",
]
raise SystemExit(subprocess.call(cmd))
