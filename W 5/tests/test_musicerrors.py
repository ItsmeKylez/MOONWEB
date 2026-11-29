"""explain_load_failure turns raw Lavalink errors into one safe sentence."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from stubs import STUB_DISCORD
from utils.musicbackend import explain_load_failure as e

ok = bad = 0
def check(name, cond):
    global ok, bad
    ok, bad = (ok + 1, bad) if cond else (ok, bad + 1)
    if not cond: print("FAIL", name)

check("login", "blocking" in e("Client [WEB] failed: This video requires login."))
check("all clients", "every client" in e("All clients failed to load the item."))
check("unavailable", "unavailable" in e("This video is unavailable"))
check("lookup", "could not load" in e("Something went wrong while looking up the track."))
check("fallback", "could not play" in e("whatever"))
check("empty", "could not play" in e(""))
check("short", all(len(e(x)) < 100 for x in ("requires login", "", "x" * 5000)))
print(f"{ok} correctas, {bad} fallidas")
sys.exit(1 if bad else 0)
