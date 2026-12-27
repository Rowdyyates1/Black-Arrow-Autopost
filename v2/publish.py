#!/usr/bin/env python3
"""Posts at most one thing per run, and only if the gate passes.

Order matters: the ledger says "started" and is saved to GitHub before Instagram is
asked to publish. If a run dies halfway, that post is held for a person instead of
being posted twice.
"""
import datetime, glob, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate, meta

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "ledger.json")
UTC = datetime.timezone.utc


def load():
    if not os.path.exists(LEDGER):
        return {"posts": {}, "stopped_until": None, "stopped_why": None}
    with open(LEDGER) as f:
        return json.load(f)

def save(led, note):
    with open(LEDGER, "w") as f:
        json.dump(led, f, indent=1, sort_keys=True)
    if os.environ.get("GITHUB_ACTIONS"):
        for c in (["git", "add", LEDGER], ["git", "commit", "-qm", note], ["git", "pull", "-q", "--rebase"], ["git", "push", "-q"]):
            subprocess.run(c, check=True)

def when(e):
    return datetime.datetime.fromisoformat(e["at"])

def trial_cap(led, cfg, now):
    days = [when(e) for e in led["posts"].values() if e["format"] == "trial_reel" and e["state"] == "posted"]
    age = (now - min(days)).days if days else 0
    return max(c for d, c in cfg["trial_ramp"] if age >= d)

def room(post, led, cfg, now):
    """Why this can't go out right now, or None."""
    if led.get("stopped_until"):
        if now < datetime.datetime.fromisoformat(led["stopped_until"]):
            return f"stopped until {led['stopped_until']}: {led['stopped_why']}"
        return f"Meta pushed back earlier ({led['stopped_why']}). A person has to clear the stop"
    live = [e for e in led["posts"].values() if e["state"] in ("posted", "started")]
    if live and now - max(map(when, live)) < datetime.timedelta(hours=cfg["min_gap_hours"]):
        return "too soon after the last one"
    day = [e for e in live if now - when(e) < datetime.timedelta(hours=24)]
    trial = post["format"] == "trial_reel"
    n = sum((e["format"] == "trial_reel") == trial for e in day)
    cap = trial_cap(led, cfg, now) if trial else cfg["page_posts_per_day"]
    return f"daily limit reached ({n} of {cap})" if n >= cap else None

def pick(led, cfg, now, base=None):
    for d in sorted(glob.glob(os.path.join(base or os.path.join(HERE, "queue"), "*"))):
        if not os.path.exists(os.path.join(d, "post.json")):
            continue
        p = gate.load(d)
        pid = os.path.basename(d)
        p["id"] = pid
        old = led["posts"].get(pid)
        if old:
            if old["state"] != "posted":
                print(f"HELD {pid}: {old['state']}, needs a person")
            continue
        bad, mark = gate.run(d, led, cfg, now.date())
        if bad:
            print(f"HOLD {pid}: " + "; ".join(bad))
            continue
        why = room(p, led, cfg, now)
        if why:
            print(f"WAIT {pid}: {why}")
            continue
        return d, p, mark
    return None

def send(p, folder, uid, cfg):
    root = os.environ["PUBLIC_BASE"].rstrip("/") + "/v2/queue/" + os.path.basename(folder)
    for n in gate.files(p):
        if not meta.reachable(f"{root}/{n}"):
            raise RuntimeError(f"Instagram would not be able to reach {n}")
    if p["format"] in ("trial_reel", "reel"):
        a = dict(media_type="REELS", video_url=f"{root}/{p['media'][0]}", cover_url=f"{root}/{p['cover']}", caption=p["caption"])
        if p["format"] == "trial_reel":
            a["trial_params"] = json.dumps({"graduation_strategy": cfg["graduation"]})
        c = meta.container(uid, **a)
    elif p["format"] == "image":
        c = meta.container(uid, image_url=f"{root}/{p['media'][0]}", caption=p["caption"])
    else:
        kids = [meta.container(uid, image_url=f"{root}/{n}", is_carousel_item="true") for n in p["media"]]
        for k in kids:
            meta.ready(k)
        c = meta.container(uid, media_type="CAROUSEL", children=",".join(kids), caption=p["caption"])
    meta.ready(c)
    return c

def main(now=None):
    now, cfg, led, uid = now or datetime.datetime.now(UTC), gate.settings(), load(), os.environ["IG_USER_ID"]
    got = pick(led, cfg, now)
    if not got:
        print("nothing to post")
        return 0
    folder, p, mark = got
    lead = p.get("cover") or p["media"][0]
    e = {"id": p["id"], "format": p["format"], "pillar": p["pillar"], "stage": p["stage"], "bet": p["bet"], "tags": p["tags"], "at": now.isoformat(),
         "state": "preparing", "fingerprint": mark, "picture": gate.picture_hash(os.path.join(folder, lead)),
         "hook_key": re.sub(r"\W+", " ", p["hook"].lower()).strip()}
    asked = False
    try:
        cid = send(p, folder, uid, cfg)
        e["state"] = "started"
        led["posts"][p["id"]] = e
        save(led, f"v2: about to post {p['id']}")
        asked = True
        e["media_id"] = meta.post(f"{uid}/media_publish", creation_id=cid)["id"]
        e["state"] = "posted"
        print(f"POSTED {p['id']} as {e['media_id']}")
    except Exception as x:
        # nothing reached Instagram unless we asked it to publish
        e["error"] = str(x)[:400]
        e["state"] = "unsure, check Instagram" if asked and getattr(x, "status", 500) >= 500 else "failed"
        led["posts"][p["id"]] = e
        if isinstance(x, meta.MetaError) and x.stop:
            led["stopped_until"] = (now + datetime.timedelta(hours=cfg["hold_after_block_hours"])).isoformat()
            led["stopped_why"] = str(x)[:300]
        print(f"FAILED {p['id']}: {x}")
    save(led, f"v2: {e['state']} {p['id']}")
    return 0 if e["state"] == "posted" else 1

if __name__ == "__main__":
    sys.exit(main())
