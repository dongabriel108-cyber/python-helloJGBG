"""Run pytest with external TCP blocked, isolated data and no provider credentials."""
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent
env = os.environ.copy()
for key in list(env):
    if key.lower() in {"http_proxy", "https_proxy", "all_proxy"}:
        env.pop(key)
env["PYTHONPATH"] = os.pathsep.join([str(root / "tests" / "offline"), str(root)])
for key in ("GROQ_API_KEY", "TAVILY_API_KEY", "GNEWS_API_KEY", "GOOGLE_FACT_CHECK_API_KEY", "GEMINI_API_KEY"):
    env[key] = ""
env["GEMINI_MODEL"] = "gemini-3.1-flash-lite"
raise SystemExit(subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=root, env=env))
