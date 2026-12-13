"""Run each test module in its own process (they patch HOME / data dirs at import)."""
import subprocess, sys
bad = 0
for m in ("engine", "proxy", "integrate", "extras", "gui"):
    r = subprocess.run([sys.executable, "-m", "unittest", f"tests.test_{m}"], capture_output=True, text=True)
    print(m, "OK" if r.returncode == 0 else "FAIL\n" + r.stderr[-800:])
    bad += r.returncode != 0
sys.exit(bad)
