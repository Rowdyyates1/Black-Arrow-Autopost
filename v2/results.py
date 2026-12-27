#!/usr/bin/env python3
"""Pulls results and ranks each post against others at the same stage, by that stage's own job."""
import datetime, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meta, publish

OUT = os.path.join(publish.HERE, "results.json")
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

def score(pillar, m):
    r = max(1, m.get("reach") or 0)
    if pillar == "top":
        return (m.get("reach") or 0) * (1 + 10 * (m.get("shares") or 0) / r)
    if pillar == "middle":
        return 1000 * ((m.get("saved") or 0) + 2 * (m.get("follows") or 0) + (m.get("profile_visits") or 0)) / r
    if pillar == "value":              # worth keeping, worth passing on
        return 1000 * (2 * (m.get("saved") or 0) + 2 * (m.get("shares") or 0) + (m.get("follows") or 0)) / r
    if pillar == "bottom":             # messages aren't in Meta's post numbers, so count them by hand or in HighLevel
        return 1000 * ((m.get("profile_visits") or 0) + 3 * (m.get("comments") or 0)) / r
    return 1000 * ((m.get("likes") or 0) + 3 * (m.get("shares") or 0)) / r

def main():
    led = publish.load()
    old = json.load(open(OUT)) if os.path.exists(OUT) else {}
    now = datetime.datetime.now(publish.UTC)
    for e in led["posts"].values():
        if e["state"] == "posted" and (now - publish.when(e)).days <= 30:
            m = pull(e["media_id"], REEL if "reel" in e["format"] else FEED)
            hrs, sc = (now - publish.when(e)).total_seconds() / 3600, round(score(e["pillar"], m), 1)
            keep = {k: v for k, v in old.get(e["id"], {}).items() if k == "day3"}
            if hrs >= 72 and "day3" not in keep and m:
                keep["day3"] = sc          # everyone is judged at the same age
            old[e["id"]] = {**keep, "pillar": e["pillar"], "stage": e["stage"], "hours": round(hrs),
                            "numbers": m, "score": sc}
    with open(OUT, "w") as f:
        json.dump(old, f, indent=1, sort_keys=True)
    for k, v in sorted(old.items(), key=lambda kv: (kv[1]["pillar"], -kv[1]["score"])):
        print(v["pillar"], v["score"], k, v["numbers"])

if __name__ == "__main__":
    main()
