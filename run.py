"""Start Haru v2:  python run.py   then open http://127.0.0.1:8800"""

import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "server"))

if __name__ == "__main__":
    runpy.run_path(os.path.join(HERE, "server", "app.py"), run_name="__main__")
