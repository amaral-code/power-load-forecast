"""One command for the daily work: python run.py

Updates the data, forecasts the next seven days, repeats the study from the stored test and writes the dashboard.
python run.py --all also trains every model of the 12-month test again (about 15 minutes).
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STEPS = ["extract.sources", *(["analysis.backtest"] if "--all" in sys.argv else []), "analysis.live", "analysis.run", "dashboard.build"]

if __name__ == "__main__":
    for step in STEPS:
        print(f"== {step}", flush=True)
        subprocess.run([sys.executable, "-X", "utf8", "-m", step], cwd=ROOT, check=True)
