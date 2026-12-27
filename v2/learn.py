#!/usr/bin/env python3
"""Turns results into the next batch's plan.

Main score: sends per reach, 3 days after posting. Every post is compared with recent posts that went
to the same people (trial or followers) at a similar length, and its pillar's own level is taken out,
so a proof post is never punished for not being a joke.

A choice (a hook style, topic, look or format) only wins after enough posts over enough weeks, then
has to win again on fresh posts. It is looked at once per batch of posts, never every day, because
peeking makes lucky streaks look like winners.

Out of every 20 slots: 13 play the odds, 4 go to choices we know least about, 2 are wild cards on
trial reels, 1 is a random approved idea to check that all this beats chance.
"""
import collections, datetime, json, math, os, random, statistics as st, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate, publish

TAGS = ("hook_style", "topic", "look", "format")
SHARE = {"top": 5, "value": 3, "middle": 2, "bottom": 1, "appreciation": 1}
SPREAD = 0.35            # how big we expect real differences to be: 0.35 is about 40% more or fewer sends
GUARDS = {"saved": 1, "likes": 1, "follows": 1, "ig_reels_avg_watch_time": 1, "reels_skip_rate": -1}   # -1: lower is better
SURE = 2.5               # how many standard errors above average before it counts. High on purpose: many choices, many looks
GUARD_ROOM = 0.25        # a winner may not make any of these more than 25% worse
FORMAT = {"top": "trial_reel"}

when = lambda p: datetime.datetime.fromisoformat(p["at"])
audience = lambda p: "trial" if p["format"] == "trial_reel" else "page"

def band(p):
    s = p.get("seconds") or 0
    return "still" if "reel" not in p["format"] else "short" if s <= 30 else "medium" if s <= 90 else "long"

def choice(p, t):
    return p["format"] if t == "format" else (p.get("tags") or {}).get(t)

def guard(m, g):
    v = m.get(g)
    return None if v is None else v if g.startswith(("ig_", "reels_")) else v / max(1, m.get("reach") or 0)

def effects(posts, results, L, snap="day3"):
    """For each post, how far it lands above or below similar posts. 0.69 means twice the sends."""
    rows = [dict(p=p, m=results[p["id"]][snap]) for p in sorted(posts, key=when) if snap in results.get(p["id"], {})]
    groups = collections.defaultdict(list)
    for r in rows:
        groups[audience(r["p"]), band(r["p"])].append(r)
    sent, seen = collections.Counter(), collections.Counter()
    for r in rows:
        sent[audience(r["p"])] += r["m"].get("shares") or 0; seen[audience(r["p"])] += r["m"].get("reach") or 0
    k = L["shrink_reach"]
    for g in groups.values():
        for r in g:
            a = audience(r["p"])
            rate = max(sent[a] / max(1, seen[a]), 1e-4)
            r["v"] = math.log(((r["m"].get("shares") or 0) + k * rate) / ((r["m"].get("reach") or 0) + k))
        # pulling small posts toward the average also shrinks real gaps, so scale back until 0.69 means "twice the sends"
        unit = st.fmean(math.log((2 * R + k) / (R + k)) for R in (max(1, r["m"].get("reach") or 0) for r in g)) / math.log(2)
        for i, r in enumerate(g):
            like = g[-L["compare_last"]:] if i >= len(g) - L["compare_last"] else g[max(0, i - L["compare_last"] // 2):i + L["compare_last"] // 2]
            base, own = st.fmean(x["v"] for x in like), [x["v"] for x in like if x["p"]["pillar"] == r["p"]["pillar"]]
            r["e"] = (r["v"] - base - len(own) / (len(own) + 5) * (st.fmean(own) - base)) / unit
    return rows

def weigh(rows, now, L):
    """Older posts count less, and no post is ever more than a quarter of the evidence."""
    w = [0.5 ** ((now - when(r["p"])).total_seconds() / 86400 / L["half_life_days"]) for r in rows]
    if len(w) * L["one_post_max_share"] > 1:
        for _ in range(50):
            top = L["one_post_max_share"] * sum(w)
            if max(w) <= top * 1.0001:
                break
            w = [min(x, top) for x in w]
    return w

def score(rows, now, L, sd):
    """(best guess, how unsure) for one choice, pulled toward zero when there is little to go on."""
    if not rows:
        return 0.0, SPREAD
    w = weigh(rows, now, L)
    mean, n = sum(a * r["e"] for a, r in zip(w, rows)) / sum(w), sum(w) ** 2 / sum(a * a for a in w)
    n = min(n, sum(w)) * min(1.0, len(rows) * L["one_post_max_share"])   # old evidence and one or two posts say little
    keep = 1 / SPREAD ** 2 + n / sd ** 2
    return n / sd ** 2 * mean / keep, keep ** -0.5

def need(sd, L):
    """Posts needed to see a doubling in sends 8 times out of 10."""
    lo, hi = L["winner_posts"]
    return min(hi, max(lo, math.ceil(2 * 7.84 * sd ** 2 / math.log(2) ** 2)))

def guards_ok(rows, everyone):
    for g, good in GUARDS.items():
        mine, all_ = ([x for x in (guard(r["m"], g) for r in rs) if x is not None] for rs in (rows, everyone))
        if len(mine) >= 5 and all_ and st.fmean(all_) > 0:
            change = st.fmean(mine) / st.fmean(all_) - 1
            if change * good < -GUARD_ROOM:
                return False
    return True

def judge(posts, results, memory, now, L):
    """Status of every choice: testing, confirming, winner or retired. memory carries it between days."""
    rows, week = effects(posts, results, L), {r["p"]["id"]: r["e"] for r in effects(posts, results, L, "day7")}
    sd = max(0.3, st.pstdev([r["e"] for r in rows])) if len(rows) >= 8 else 0.8
    by = collections.defaultdict(list)
    for r in rows:
        for t in TAGS:
            if choice(r["p"], t):
                by[f"{t}: {choice(r['p'], t)}"].append(r)
    out, enough = {}, need(sd, L)
    for name, rs in by.items():
        old = memory.get(name) or {"status": "testing", "looked_at": 0}
        guess, unsure = score(rs, now, L, sd)
        n, span = len(rs), (when(rs[-1]["p"]) - when(rs[0]["p"])).days
        me = {**old, "posts": n, "score": round(guess, 3), "unsure": round(unsure, 3)}
        if me["status"] in ("testing", "retired") and n >= me["looked_at"] + enough and span >= L["winner_days"]:
            me["looked_at"], me["status"] = n, "testing"
            w = weigh(rs, now, L)
            mean, eff = sum(a * r["e"] for a, r in zip(w, rs)) / sum(w), sum(w) ** 2 / sum(a * a for a in w)
            again = [week[r["p"]["id"]] for r in rs if r["p"]["id"] in week]
            if mean > SURE * sd / eff ** 0.5 and guards_ok(rs, rows) and (not again or st.fmean(again) > 0):
                me.update(status="confirming", since=rs[-1]["p"]["at"])
        elif me["status"] == "confirming":
            fresh = [r for r in rs if r["p"]["at"] > me["since"]][:L["confirm_posts"]]
            if len(fresh) == L["confirm_posts"]:
                me["status"] = "winner" if st.fmean(r["e"] for r in fresh) > 0 and guards_ok(rs, rows) else "testing"
        elif me["status"] == "winner" and n >= 10 and st.fmean(r["e"] for r in rs[-10:]) < 0:
            me["status"] = "testing"                                              # it stopped working
        out[name] = me
    known = sorted(v["score"] for v in out.values() if v["posts"] >= 3)
    if len(known) >= 4:
        low = known[max(0, len(known) // 4 - 1)]
        for v in out.values():
            if v["status"] == "testing" and v["posts"] >= L["retire_posts"] and v["score"] <= low and v["score"] < 0:
                v["status"] = "retired"
    return out, rows, enough

def scorers(rows, L):
    """Do the people and models who guess beforehand guess well? Drop the ones who don't."""
    got = collections.defaultdict(list)
    for r in rows:
        for f in r["p"].get("forecasts") or []:
            got[f.get("by") or "?"].append((f["score"], r["e"]))
    def ranks(xs):
        order = sorted(xs)
        return [order.index(x) + (order.count(x) - 1) / 2 for x in xs]
    out = {}
    for who, xs in got.items():
        a, b = ranks([x for x, _ in xs]), ranks([y for _, y in xs])
        r = st.correlation(a, b) if len(xs) > 2 and len(set(a)) > 1 and len(set(b)) > 1 else 0.0
        out[who] = {"posts": len(xs), "tracks": round(r, 2), "use": len(xs) < L["judge_check_posts"] or r >= 0.1}
    return out

def forecast(post, judges):
    """Average of the scorers we still trust, pulled halfway to the middle because guesses run high."""
    s = [f["score"] for f in post.get("forecasts") or [] if judges.get(f.get("by") or "?", {}).get("use", True)]
    return round(50 + (st.fmean(s) - 50) / 2, 1) if s else 50.0

def resting(posts, now, L):
    out = {}
    for t, days in L["rest_days"].items():
        k = "hook_key" if t == "hook" else t
        out[t] = sorted({p[k] for p in posts if p.get(k) and (now - when(p)).days < days})
    return out

def trouble(posts, results, now):
    """One day numbers are only for this: a post that reached nobody, or reach that fell off a cliff."""
    out, dropped = [], None
    for who in ("trial", "page"):
        mine = [p for p in sorted(posts, key=when) if audience(p) == who]
        ones = [(p, results[p["id"]]["day1"].get("reach") or 0) for p in mine if "day1" in results.get(p["id"], {})]
        if len(ones) >= 6:
            usual = st.median(r for _, r in ones[-23:-3])
            if st.median(r for _, r in ones[-3:]) < 0.3 * usual:
                dropped = max(when(p) for p, _ in ones[-3:]).date().isoformat()
                out.append(f"reach dropped on {who} posts: check Account Status in the app before anything else goes out")
        out += [f"{p['id']} reached nobody in its first day" for p, r in ones[-3:] if r == 0]
    return out, dropped

def plan(posts, results, n=10, seed=0, memory=None, now=None, L=None, ideas=(), talks=None):
    L, now, rng = L or gate.settings()["learning"], now or datetime.datetime.now(publish.UTC), random.Random(seed)
    state, rows, enough = judge(posts, results, memory or {}, now, L)
    rest, last = resting(posts, now, L), {}
    for p in posts:
        for t in TAGS:
            if choice(p, t):
                last[t, choice(p, t)] = max(last.get((t, choice(p, t)), when(p)), when(p))
    names = [p for p, w in SHARE.items() for _ in range(w)]
    out = []
    for i in range(n):
        at = len(posts) + i
        deck = [b for b, c in L["slots_of_20"].items() for _ in range(c)]
        random.Random(f"deck{at // 20}").shuffle(deck)
        order = names[:]; random.Random(f"pillar{at // len(names)}").shuffle(order)
        bet, pillar = deck[at % 20], order[at % len(names)]
        if bet == "wild":
            pillar = "top"
        def pick(t):
            """Thompson sampling: draw one guess per choice from what we know, play the best draw."""
            best = None
            for (tag, v) in last:
                s = state.get(f"{tag}: {v}") or {"status": "testing", "score": 0.0, "unsure": SPREAD}
                if tag != t or s["status"] == "retired" or (t == "format" and (v == "trial_reel") != (pillar in FORMAT)):
                    continue
                tired = L["recent_use_penalty"] * 0.5 ** ((now - last[tag, v]).total_seconds() / 86400 / L["recent_use_half_life_days"])
                d = rng.gauss(s["score"], s["unsure"]) - tired
                if best is None or d > best[0]:
                    best = (d, v)
            return best and best[1]
        keep = {t: v for t in TAGS for v in [pick(t)] if v}
        if pillar in FORMAT:
            keep["format"] = FORMAT[pillar]
        slot = {"pillar": pillar, "bet": bet}
        if bet == "wild":
            slot.update(keep={"format": "trial_reel"}, do="Use a hook style, topic or look we have never used. Same gate as everything else.")
        elif bet == "holdout":
            slot.update(keep={}, do="Take an approved idea at random and ignore the scores.", idea=rng.choice(list(ideas)) if ideas else None)
        elif bet == "remix":
            t = rng.choice(TAGS[:3])
            few = sorted((state.get(f"{t}: {v}", {"posts": 0})["posts"], rng.random(), v) for (tag, v) in last if tag == t and state.get(f"{t}: {v}", {}).get("status") != "retired")
            if few:
                keep[t] = few[0][2]
            slot.update(keep=keep, do=f"We know least about this {t.replace('_', ' ')}. Test it with everything else as listed.")
        else:
            slot.update(keep=keep, do="Play these. Change one other thing." if set(keep) - {"format"} else "Nothing to go on yet. Pick a mix this pillar has used least.")
        out.append(slot)
    judges, (alerts, dropped) = scorers(rows, L), trouble(posts, results, now)
    month = now.strftime("%Y-%m")
    if len(posts) >= 10 and (talks or {}).get(month) is None:
        alerts.append(f"nobody has counted this month's qualified conversations ({month})")
    return {"next": out, "choices": state, "posts_needed_per_choice": enough, "resting": rest, "scorers": judges, "alerts": alerts,
            "reach_dropped_on": dropped, "full_review_due": len(rows) >= L["full_review_posts"], "judged_posts": len(rows),
            "already_used": {t: sorted({v for (tag, v) in last if tag == t}) for t in TAGS}}

def main():
    cfg = gate.settings()
    if not cfg["private_loaded"]:
        print("the private folder isn't connected, so there is nothing to learn from")
        return
    def private(name):
        f = os.path.join(gate.PRIVATE, name)
        return json.load(open(f)) if os.path.exists(f) else {}
    posts = [p for p in publish.load()["posts"].values() if p["state"] == "posted"]
    now = datetime.datetime.now(publish.UTC)
    p = plan(posts, private("results.json"), seed=now.date().isoformat(), memory=private("plan.json").get("choices"), now=now, L=cfg["learning"],
             ideas=private("ideas.json").get("approved", []), talks=private("conversations.json"))
    with open(os.path.join(gate.PRIVATE, "plan.json"), "w") as f:
        json.dump(p, f, indent=1, sort_keys=True)
    print(f"plan made from {p['judged_posts']} judged posts, {len(p['alerts'])} alerts")

if __name__ == "__main__":
    main()
