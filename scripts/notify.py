"""Turn health-check issues into notifications.

Usage: python3 notify.py "<issue 1>" "<issue 2>" ...   (no args = all clear)

Channels:
  - desktop notification: macOS osascript / Linux notify-send (skipped if unavailable)
  - your own command, if `notify.command` is set in ~/.openviking/sources.json.
    It is called as: <command...> <title> <body>
    Use it to create a task in your work IM / task tool, so the reminder lands
    where you already look every day.

Dedup: an issue is sent once when it first appears; a "已恢复" message is sent
when it clears. State lives in ~/.openviking/state/notified.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HOME = Path.home() / ".openviking"
CONF = HOME / "sources.json"
STATE = HOME / "state" / "notified.json"
LOG = HOME / "logs" / "notify.log"
TAG = "[viking-solo] "


def log(msg):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(f"{datetime.now():%F %T} {msg}\n")


def user_command():
    if not CONF.exists():
        return None
    cmd = json.loads(CONF.read_text()).get("notify", {}).get("command")
    return [os.path.expanduser(c) for c in cmd] if cmd else None


def send(title, body):
    cmd = user_command()
    if cmd:
        try:
            p = subprocess.run(cmd + [TAG + title, body], capture_output=True, text=True, timeout=60)
            if p.returncode:
                raise RuntimeError((p.stderr or p.stdout).strip()[-300:])
        except Exception as ex:
            log(f"自定义通知失败「{title}」：{ex}")
    desktop(TAG + title, body[:200])


def desktop(title, body):
    if sys.platform == "darwin":
        # title/body go in as argv, not spliced into the AppleScript source
        cmd = ["osascript", "-e", "on run argv", "-e",
               "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run",
               title, body]
    elif shutil.which("notify-send"):
        cmd = ["notify-send", title, body]
    else:
        return  # headless Linux / WSL: rely on notify.command and attention.md
    try:
        subprocess.run(cmd, capture_output=True, timeout=10)
    except Exception as ex:
        log(f"桌面通知失败「{title}」：{ex}")


def key(issue):
    # Dedup on the issue kind, not its counts: "有 1 个…失败" and "有 12 个…失败" are the same issue,
    # so a changed number neither re-alerts nor fires a false "已恢复".
    return re.sub(r"\d+", "N", issue.split("：")[0])


def main():
    current = {key(i): i for i in sys.argv[1:]}
    sent = {key(i): i for i in json.loads(STATE.read_text())} if STATE.exists() else {}
    for k in sorted(current.keys() - sent.keys()):
        send(current[k].split("：")[0], current[k])
        log(f"sent: {current[k]}")
    for k in sorted(sent.keys() - current.keys()):
        send("已恢复：" + sent[k].split("：")[0], "之前的问题已不再出现：" + sent[k])
        log(f"recovered: {sent[k]}")
    for k in sorted(current.keys() & sent.keys()):
        if current[k] != sent[k]:
            log(f"unchanged issue, count moved (not notified): {sent[k]} -> {current[k]}")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(sorted(current.values()), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
