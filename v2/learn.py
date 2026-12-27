#!/usr/bin/env python3
"""Turns results into the next batch's plan.

Posts are only compared with posts in the same pillar, and only once they are 3 days old.
    proven  about 60%: repeat the best mix, change one thing
    remix   about 20%: a winner from one pillar's idea in a new look
    wild    about 20%: must use something never tried before. Always at least one in five
Until a pillar has 5 finished posts there is no "winner", so it explores instead of guessing.
Anything used 3 times in the last 10 posts rests, even if it is winning.
"""
import collections, json, os, random, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import publish

TAGS = ("hook_style", "topic", "look", "offer")
SHARE = {"top": 5, "value": 3, "middle": 2, "bottom": 1, "appreciation": 1}
ENOUGH, PRIOR = 5, 4

def rank(posts, results):
    """How far above or below its own pillar each choice lands, pulled toward zero when there are few posts."""
    out = {}
    for pillar in SHARE:
        done = [(p, results[p["id"]]["day3"]) for p in posts if p["pillar"] == pillar and "day3" in results.get(p["id"], {})]
        if len(done) < ENOUGH:
            out[pillar] = {"posts": len(done), "ready": False, "best": {}, "scores": {}}
            continue
        order = sorted(s for _, s in done)
        place = lambda s: (sum(x < s for x in order) + 0.5 * (sum(x == s for x in order) - 1)) / max(1, len(order) - 1) - 0.5
        got = collections.defaultdict(list)
        for p, s in done:
            for t in TAGS:
                if (p.get("tags") or {}).get(t):
                    got[t, p["tags"][t]].append(place(s))
        scores = {f"{t}: {v}": round(sum(x) / (len(x) + PRIOR), 3) for (t, v), x in got.items()}
        best = {}
        for t in TAGS:
            c = [(sum(x) / (len(x) + PRIOR), v) for (tt, v), x in got.items() if tt == t and len(x) >= 2]
            if c and max(c)[0] > 0.05:
                best[t] = max(c)[1]
        out[pillar] = {"posts": len(done), "ready": True, "best": best, "scores": scores}
    return out

def resting(posts):
    last = sorted(posts, key=lambda p: p["at"])[-10:]
    n = collections.Counter((t, (p.get("tags") or {}).get(t)) for p in last for t in TAGS if t != "offer")
    return sorted(f"{t}: {v}" for (t, v), c in n.items() if v and c >= 3)

def plan(posts, results, n=10, seed=0):
    rng, ranks, rest = random.Random(seed), rank(posts, results), resting(posts)
    used = {t: sorted({(p.get("tags") or {}).get(t) for p in posts} - {None}) for t in TAGS}
    names = [p for p, w in SHARE.items() for _ in range(w)]
    slots = [names[i % len(names)] for i in range(n)]
    rng.shuffle(slots)
    wild = set(rng.sample(range(n), max(1, round(n * 0.2))))
    out = []
    for i, pillar in enumerate(slots):
        r = ranks[pillar]
        keep = {t: v for t, v in r["best"].items() if f"{t}: {v}" not in rest}
        if i in wild:
            bet, do = "wild", "Try a hook style, topic or look that is not in already_used. Same quality gate, no exceptions."
            keep = {}
        elif not keep:
            bet, do = "remix", "No clear winner here yet. Pick a mix this pillar has used least."
        elif i % 4 == 3:
            bet, do = "remix", "Keep the winning topic or hook, put it in a look this pillar has not used."
        else:
            bet, do = "proven", "Keep these choices and change exactly one other thing, so we learn what mattered."
        out.append({"pillar": pillar, "bet": bet, "keep": keep, "do": do})
    return {"next": out, "resting": rest, "already_used": used, "by_pillar": ranks}

def main():
    led = publish.load()
    f = os.path.join(publish.HERE, "results.json")
    results = json.load(open(f)) if os.path.exists(f) else {}
    posts = [p for p in led["posts"].values() if p["state"] == "posted"]
    p = plan(posts, results, seed=len(posts))
    with open(os.path.join(publish.HERE, "plan.json"), "w") as f:
        json.dump(p, f, indent=1, sort_keys=True)
    for s in p["next"]:
        print(s["bet"], s["pillar"], s["keep"])

if __name__ == "__main__":
    main()
