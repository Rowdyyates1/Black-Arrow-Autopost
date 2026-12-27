#!/usr/bin/env python3
"""Pulls each post's numbers and keeps three snapshots: at 1 day, 3 days and 7 days.

1 day is only for spotting trouble. 3 days is what posts are judged on. 7 days is the recheck.
Every snapshot is taken once and never changed, so all posts are judged at the same age.
"""
import datetime, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate, meta, publish

OUT = os.path.join(gate.PRIVATE, "results.json")
REEL = ["reach", "views", "shares", "saved", "likes", "comments", "reposts", "ig_reels_avg_watch_time", "reels_skip_rate"]
FEED = ["reach", "views", "shares", "saved", "likes", "comments", "reposts", "follows", "profile_visits"]

def pull(mid, names):
    got = {}
    for n in names:                    # one at a time, so one refused number doesn't lose the rest
        try:
            d = meta.get(f"{mid}/insights", metric=n)["data"][0]
            got[n] = d["values"][0]["value"] if d.get("values") else (d.get("total_value") or {}).get("value")
        except meta.MetaError as e:
            if e.stop:
                raise
        except (KeyError, IndexError):
            pass
    return got

def snapshot(row, hours, numbers, cfg):
    """Adds the snapshots that are due. A late pull is thrown away instead of being passed off as on time."""
    L = cfg["learning"]
    for name, at, late in (("day1", L["alert_hours"], 24), ("day3", L["decide_hours"], 36), ("day7", L["recheck_hours"], 48)):
        if name not in row and at <= hours < at + late and numbers.get("reach") is not None:
            row[name] = numbers
    return row

def main():
    cfg = gate.settings()
    if not cfg["private_loaded"]:
        print("the private folder isn't connected, so there is nowhere to keep results")
        return
    led, now = publish.load(), datetime.datetime.now(publish.UTC)
    rows = json.load(open(OUT)) if os.path.exists(OUT) else {}
    for e in led["posts"].values():
        hours = (now - publish.when(e)).total_seconds() / 3600
        if e["state"] == "posted" and hours <= 24 * 10:
            m = pull(e["media_id"], REEL if "reel" in e["format"] else FEED)
            rows[e["id"]] = snapshot({**rows.get(e["id"], {}), "latest": m, "hours": round(hours)}, hours, m, cfg)
    with open(OUT, "w") as f:
        json.dump(rows, f, indent=1, sort_keys=True)
    print(f"{len(rows)} posts have numbers")

if __name__ == "__main__":
    main()
