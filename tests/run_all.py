"""Run every test file; exit code 1 if any fails.   Usage: python tests/run_all.py"""
import os
import subprocess
import sys

here = os.path.dirname(os.path.abspath(__file__))
failed = []
for name in ("test_core_flow.py", "test_agents.py", "test_chatbot.py", "ui_smoke.py", "ui_apptest.py"):
    print(f"\n=== {name} ===", flush=True)
    r = subprocess.run([sys.executable, os.path.join(here, name)], cwd=os.path.join(here, ".."))
    if r.returncode:
        failed.append(name)
print("\n" + ("ALL TESTS PASSED" if not failed else f"FAILED: {', '.join(failed)}"))
sys.exit(1 if failed else 0)
