"""Daily upstream check for OpenViking: find new releases, pre-test them in a throwaway
venv, and watch a few upstream issues. Never switches versions automatically.

Prints one issue line per finding (consumed by daily-sync.sh -> notify.py).

Pre-test, isolated from the running server:
  1. install the new version into a temp venv (the uv tool install is untouched)
  2. load ~/.openviking/ov.conf with that version's config model
  3. start that version's server on a spare port against an empty workspace and hit /health
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HOME = Path.home() / ".openviking"
CONF = HOME / "ov.conf"
STATE = HOME / "state" / "upstream.json"
WATCH = {"8406": "lock lease failure (issue)", "8422": "lock heartbeat fix (PR)", "7266": "extraction batching (PR)"}
PORT = 1944
NOPROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "openviking-upgrade-check"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.load(r)


def installed():
    out = subprocess.run(["uv", "tool", "list"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        if line.startswith("openviking "):
            return line.split()[1].lstrip("v")
    return None


def watch_status():
    """Return {num: 'open'|'closed'|'merged'}; unknown on rate limit or network error."""
    res = {}
    for n in WATCH:
        try:
            d = get_json(f"https://api.github.com/repos/volcengine/OpenViking/issues/{n}")
            s = d["state"]
            if d.get("pull_request") and get_json(d["pull_request"]["url"]).get("merged"):
                s = "merged"
            res[n] = s
        except Exception:
            res[n] = "unknown"
    return res


def pretest(version):
    """Return (ok, detail)."""
    tmp = Path(tempfile.mkdtemp(prefix="ov-pretest-"))
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    try:
        venv = tmp / "venv"
        subprocess.run(["uv", "venv", "-q", str(venv)], check=True, capture_output=True)
        py = str(venv / "bin" / "python")
        p = subprocess.run(["uv", "pip", "install", "-q", "--python", py, f"openviking=={version}"],
                           capture_output=True, text=True, timeout=900)
        if p.returncode:
            return False, "install failed: " + p.stderr.strip()[-200:]
        check = ("import json,sys;from openviking_cli.utils.config.open_viking_config import OpenVikingConfig as C;"
                 "c=C.from_dict(json.load(open(sys.argv[1])));"
                 "print('config-ok', c.output_language_override, c.vlm.max_concurrent, c.vlm.reasoning_effort)")
        p = subprocess.run([py, "-c", check, str(CONF)], capture_output=True, text=True, env=env, timeout=120)
        if p.returncode:
            return False, "ov.conf no longer loads: " + p.stderr.strip()[-300:]
        conf = json.loads(CONF.read_text())
        conf["server"]["port"] = PORT
        conf["storage"]["workspace"] = str(tmp / "data")
        conf.pop("ingest", None)
        (tmp / "ov.conf").write_text(json.dumps(conf))
        env["OPENVIKING_CONFIG_FILE"] = str(tmp / "ov.conf")
        srv = subprocess.Popen([str(venv / "bin" / "openviking-server")], env=env, cwd=tmp,
                               stdout=open(tmp / "server.log", "w"), stderr=subprocess.STDOUT)
        try:
            for _ in range(60):
                try:
                    with NOPROXY.open(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
                        h = json.load(r)
                    if h.get("healthy") and h.get("version") == version:
                        return True, "config loads and temp server /health is OK"
                except Exception:
                    pass
                if srv.poll() is not None:
                    break
                time.sleep(2)
            tail = (tmp / "server.log").read_text()[-300:]
            return False, "temp server did not start: " + tail
        finally:
            srv.terminate()
            try:
                srv.wait(15)
            except subprocess.TimeoutExpired:
                srv.kill()
    except Exception as ex:
        return False, f"pretest error: {ex}"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    issues = []
    cur = installed()
    try:
        latest = get_json("https://pypi.org/pypi/openviking/json")["info"]["version"]
    except Exception:
        latest = None
    if latest and cur and latest != cur:
        if state.get("pretested") != latest:
            ok, detail = pretest(latest)
            state.update(pretested=latest, pretest_ok=ok, pretest_detail=detail)
        verdict = "pretest passed" if state["pretest_ok"] else "pretest FAILED"
        issues.append(f"OpenViking {latest} is available (current {cur}), {verdict}: "
                      f"{state['pretest_detail']}. Upgrading is manual.")
    ws = watch_status()
    old = state.get("watch", {})
    state["watch"] = {n: (s if s != "unknown" else old.get(n, "open")) for n, s in ws.items()}
    # Keep reporting a merged/closed item until the installed version changes.
    seen = state.setdefault("done_at_version", {})
    for n, s in state["watch"].items():
        if s in ("closed", "merged"):
            seen.setdefault(n, cur)
            if seen[n] == cur:
                issues.append(f"Upstream #{n} {WATCH[n]} is {'merged' if s == 'merged' else 'closed'}; "
                              f"it will ship in a PyPI release, which gets pre-tested here automatically.")
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    for i in issues:
        print(i)


if __name__ == "__main__":
    sys.exit(main())
