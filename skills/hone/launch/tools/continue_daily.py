"""Daily step of /hone launch: keep adding Juwen's products to the launch sites he approved, a few a day.

Run by the Windows scheduled task "hone-launch-continue" (see launch/README.md, "Daily task").
Each run does two things, both with the approval words stored in ledger.json:

1. Product Hunt: `ph_launch.py continue` gives each undated draft the next free day once Product
   Hunt's date range reaches it, and submits it.
2. PeerPush: `peerpush_web.py book` puts the next 2 products in the free launch queue (2 a day, so
   they do not all launch on the same day). It needs the automation browser, where Juwen is signed
   in; when that browser is closed this script starts it again from ledger.json "automation".

One line per product goes to launch/continue.log. When both sites are finished the task removes
itself. It never pays, never presses a paid button and never touches the ads tools.

    python continue_daily.py            run once now
    python continue_daily.py --dry      only report what is left, change nothing

Stop it by hand:  schtasks /Delete /TN hone-launch-continue /F
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LOG = ROOT / "continue.log"
TASK = "hone-launch-continue"
LOCAL_PROXY = ("127.0.0.1", 3128)
REMEMBER = Path.home() / ".vector" / "skills" / "cairn-memory" / "remember.py"
STATUS_PUSH = ROOT.parent / "statusbot" / "collect.py"
PH_DONE = ("scheduled", "submitted", "live")
PEERPUSH_DONE = ("in free queue", "skipped")


def log(text):
    with open(LOG, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(time.strftime("%Y-%m-%d %H:%M ") + text.rstrip() + "\n")


def proxy_env():
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["NO_PROXY"] = "127.0.0.1,localhost"
    try:
        socket.create_connection(LOCAL_PROXY, timeout=3).close()
        env["HTTPS_PROXY"] = "http://localhost:%d" % LOCAL_PROXY[1]
    except OSError:
        env.pop("HTTPS_PROXY", None)  # no local proxy running: go direct
    return env


def ledger():
    return json.loads((ROOT / "ledger.json").read_text(encoding="utf-8"))


def products():
    return json.loads((ROOT / "products.json").read_text(encoding="utf-8"))["products"]


def left():
    """Products Product Hunt has not scheduled yet."""
    entries = ledger().get("producthunt", {})
    return [item["id"] for item in products()
            if item.get("status") == "eligible" and entries.get(item["id"], {}).get("status") not in PH_DONE]


def peerpush_left():
    """Products not in PeerPush's free queue yet."""
    entries = ledger().get("peerpush", {})
    return [item["id"] for item in products() if entries.get(item["id"], {}).get("status") not in PEERPUSH_DONE]


def todo_once(python, text):
    """Add a Cairn todo, but not the same one every day."""
    marker = "todo added: " + text[:120]
    if LOG.exists() and marker in LOG.read_text(encoding="utf-8", errors="replace"):
        return
    log(marker)
    if REMEMBER.exists():
        subprocess.run([python, str(REMEMBER), "add", "todo: " + text + " #queue #needs-me"],
                       capture_output=True, text=True, timeout=120)


def browser_up(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=3).close()
        return True
    except OSError:
        return False


def start_browser():
    """Open the automation browser (its own profile, never Juwen's work profile) when it is closed."""
    browser = ledger().get("automation", {}).get("browser", {})
    port = int(browser.get("port", 9474))
    if browser_up(port):
        return True
    exe, profile = browser.get("exe", ""), browser.get("profile", "")
    if not (exe and Path(exe).exists() and profile and Path(profile).exists()):
        return False
    subprocess.Popen([exe, "--user-data-dir=" + profile, "--remote-debugging-port=%d" % port, "--remote-allow-origins=*",
                      "--no-first-run", "--no-default-browser-check", "--disable-backgrounding-occluded-windows",
                      "--disable-renderer-backgrounding", "--disable-background-timer-throttling",
                      "--new-window", "https://peerpush.com/user/products"])
    for _ in range(20):
        time.sleep(2)
        if browser_up(port):
            time.sleep(5)
            return True
    return False


def run_tool(python, arguments, timeout):
    run = subprocess.run([python] + arguments, capture_output=True, text=True, encoding="utf-8", errors="replace",
                         env=proxy_env(), timeout=timeout)
    lines = [line for line in (run.stdout + run.stderr).splitlines() if line.strip()]
    for line in lines[-40:]:
        log(line)
    return lines


def producthunt_step(python):
    lines = run_tool(python, [str(HERE / "ph_launch.py"), "continue"], 1500)
    refused = [line for line in lines if " waits: " not in line and " applied " not in line]
    if refused:
        todo_once(python, "/hone launch daily task stopped on Product Hunt: " + refused[0][:160])


def peerpush_step(python):
    words = ledger().get("approval_2", {}).get("words", "")
    if not words:
        log("PeerPush: no approval words in ledger.json (approval_2); nothing sent")
        return
    if not start_browser():
        log("PeerPush: the automation browser is not running and could not be started; nothing sent")
        todo_once(python, "/hone launch: open the automation Edge window (profile in ledger.json > automation > browser) so the daily task can go on with PeerPush")
        return
    lines = run_tool(python, [str(HERE / "peerpush_web.py"), "book", "-", "--approved", words], 900)
    stopped = [line for line in lines if "STOPPED" in line or "Traceback" in line]
    if stopped:
        todo_once(python, "/hone launch daily task stopped on PeerPush: " + stopped[0][:160])


def status_push(python):
    """Send the fresh state to the Telegram status bot (statusbot/collect.py); never stops the launch run."""
    if not STATUS_PUSH.exists():
        return
    try:
        run = subprocess.run([python, str(STATUS_PUSH)], capture_output=True, text=True, encoding="utf-8",
                             errors="replace", env=proxy_env(), timeout=600)
        lines = [line for line in (run.stdout + run.stderr).splitlines() if line.strip()]
        log("status bot: " + (lines[-1][:200] if lines else "exit %d" % run.returncode))
    except Exception as error:
        log("status bot push failed: " + str(error).splitlines()[0][:200])


def main(argv):
    waiting, queue = left(), peerpush_left()
    if "--dry" in argv:
        print(len(waiting), "not scheduled yet on Product Hunt:", ", ".join(waiting))
        print(len(queue), "not in the PeerPush free queue yet:", ", ".join(queue))
        return 0
    python = sys.executable.replace("pythonw.exe", "python.exe")
    if waiting:
        try:
            producthunt_step(python)
        except Exception as error:  # one site failing must not stop the other
            log("Product Hunt step failed: " + str(error).splitlines()[0][:200])
    if queue:
        try:
            peerpush_step(python)
        except Exception as error:
            log("PeerPush step failed: " + str(error).splitlines()[0][:200])
    waiting, queue = left(), peerpush_left()
    if not waiting and not queue:
        log("every product is scheduled on Product Hunt and queued on PeerPush; removing the daily task")
        subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], capture_output=True, text=True)
    else:
        log("left: Product Hunt %d (%s) | PeerPush %d" % (len(waiting), ", ".join(waiting) or "none", len(queue)))
    status_push(python)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
