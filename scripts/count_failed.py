"""Count import tasks that still need attention, for the daily health check.

A failed task counts only if it failed within the last 24 hours and no later task
on the same resource completed (a successful retry clears it). A gateway
risk-control block is skipped: it is content-based and retrying never helps.
Reads the persisted task records directly; prints one integer.
"""
import json
import sys
import time
from pathlib import Path

TASKS = Path.home() / ".openviking/data/viking/default/_system/tasks/default"
WINDOW = 24 * 3600
STUCK = 30 * 60

latest_ok = {}
failed = []
for f in TASKS.glob("*.json"):
    try:
        d = json.loads(f.read_text())
    except (OSError, ValueError):
        continue
    rid, ts = d.get("resource_id"), d.get("updated_at") or 0
    if d.get("status") == "completed":
        latest_ok[rid] = max(latest_ok.get(rid, 0), ts)
    elif d.get("status") == "failed":
        if "risk_control" in str(d.get("error")):
            continue
        failed.append((rid, ts))

now = time.time()
if "--stuck" in sys.argv:
    # running/pending with no update for 30 min: a stuck task can sit for a day unnoticed
    print(sum(1 for f in TASKS.glob("*.json")
              if (d := json.loads(f.read_text())).get("status") in ("running", "pending")
              and now - (d.get("updated_at") or 0) > STUCK))
else:
    print(sum(1 for rid, ts in failed if now - ts <= WINDOW and latest_ok.get(rid, 0) <= ts))
