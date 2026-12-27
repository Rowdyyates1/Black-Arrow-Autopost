#!/usr/bin/env python3
"""Posts at most one thing per run, and only if the gate passes.

Order matters: the ledger says "started" and is saved to GitHub before Instagram is
asked to publish. If a run dies halfway, that post is held for a person instead of
being posted twice.

The queue, the ledger and the results sit in the private folder. Only the finished media of a post
that is going out right now is copied into this public repo, because Instagram has to be able to fetch it.
"""
import datetime, glob, json, os, re, shutil, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gate, meta

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(gate.PRIVATE, "ledger.json")
QUEUE = os.path.join(gate.PRIVATE, "queue")
UTC = datetime.timezone.utc


def load():
    if not os.path.exists(LEDGER):
        return {"posts": {}, "stopped_until": None, "stopped_why": None}
    with open(LEDGER) as f:
        return json.load(f)

def push(where, what, note):
    if os.environ.get("GITHUB_ACTIONS"):
        for c in (["git", "add", what], ["git", "commit", "-qm", note], ["git", "pull", "-q", "--rebase"], ["git", "push", "-q"]):
            subprocess.run(c, check=True, cwd=where)

def save(led, note):
    with open(LEDGER, "w") as f:
        json.dump(led, f, indent=1, sort_keys=True)
    push(gate.PRIVATE, LEDGER, note)

def tell(short, detail=""):
    """The run log on GitHub is public, so it only gets the short version."""
    print(short if os.environ.get("GITHUB_ACTIONS") or not detail else f"{short}: {detail}")
    if detail:
        with open(os.path.join(gate.PRIVATE, "last_run.txt"), "a") as f:
            f.write(f"{datetime.datetime.now(UTC):%Y-%m-%d %H:%M} {short}: {detail}\n")

def when(e):
    return datetime.datetime.fromisoformat(e["at"])

def trial_cap(led, cfg, now):
    days = [when(e) for e in led["posts"].values() if e["format"] == "trial_reel" and e["state"] == "posted"]
    age = (now - min(days)).days if days else 0
    return max(c for d, c in cfg["trial_ramp"] if age >= d)

def account_checked(now, cfg):
    """Somebody has to look at Account Status in the app every week, and again after a sudden drop."""
    f = os.path.join(gate.PRIVATE, "account_check.json")
    c = json.load(open(f)) if os.path.exists(f) else {}
    if c.get("ok") is not True:
        return "Account Status hasn't been checked, or it showed a warning"
    seen = datetime.date.fromisoformat(c["on"])
    if (now.date() - seen).days > cfg["account_check_max_age_days"]:
        return "Account Status needs its weekly check"
    f = os.path.join(gate.PRIVATE, "plan.json")
    drop = (json.load(open(f)) if os.path.exists(f) else {}).get("reach_dropped_on")
    if drop and seen <= datetime.date.fromisoformat(drop):
        return "reach dropped, so Account Status has to be checked again"
    return None

def too_alike(post, day):
    """Trial reels on the same day have to be really different from each other."""
    mine = post.get("tags") or {}
    return next((e["id"] for e in day if e["format"] == "trial_reel" and e.get("tags")
                 and sum(mine.get(t) == e["tags"].get(t) for t in ("hook_style", "topic", "look")) >= 2), None)

def room(post, led, cfg, now):
    """Why this can't go out right now, or None."""
    why = account_checked(now, cfg)
    if why:
        return why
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
    if n >= cap:
        return f"daily limit reached ({n} of {cap})"
    twin = too_alike(post, day) if trial else None
    return f"too much like {twin}, which went out today" if twin else None

def pick(led, cfg, now, base=None):
    for d in sorted(glob.glob(os.path.join(base or QUEUE, "*"))):
        if not os.path.exists(os.path.join(d, "post.json")):
            continue
        p = gate.load(d)
        pid = os.path.basename(d)
        p["id"] = pid
        old = led["posts"].get(pid)
        if old:
            if old["state"] != "posted":
                tell(f"HELD {pid}", f"{old['state']}, needs a person")
            continue
        bad, mark = gate.run(d, led, cfg, now.date())
        if bad:
            tell(f"HOLD {pid}", "; ".join(bad))
            continue
        why = room(p, led, cfg, now)
        if why:
            tell(f"WAIT {pid}", why)
            continue
        return d, p, mark
    return None

def show(p, folder, mark):
    """Copies the media to a public folder with a meaningless name and gives back its address."""
    to = os.path.join(HERE, "media", mark[:20])
    os.makedirs(to, exist_ok=True)
    for n in gate.files(p):
        shutil.copy(os.path.join(folder, n), to)
    push(HERE, to, "v2: media")
    return os.environ["PUBLIC_BASE"].rstrip("/") + "/v2/media/" + mark[:20]

def send(p, folder, uid, cfg, mark):
    root = show(p, folder, mark)
    label = {"is_ai_generated": "true"} if (p.get("ai") or {}).get("label") else {}
    for n in gate.files(p):
        if not meta.reachable(f"{root}/{n}"):
            raise RuntimeError(f"Instagram would not be able to reach {n}")
    if p["format"] in ("trial_reel", "reel"):
        a = dict(media_type="REELS", video_url=f"{root}/{p['media'][0]}", cover_url=f"{root}/{p['cover']}", caption=p["caption"], **label)
        if p["format"] == "trial_reel":
            a["trial_params"] = json.dumps({"graduation_strategy": cfg["graduation"]})
        c = meta.container(uid, **a)
    elif p["format"] == "image":
        c = meta.container(uid, image_url=f"{root}/{p['media'][0]}", caption=p["caption"], **label)
    else:
        kids = [meta.container(uid, image_url=f"{root}/{n}", is_carousel_item="true") for n in p["media"]]
        for k in kids:
            meta.ready(k)
        c = meta.container(uid, media_type="CAROUSEL", children=",".join(kids), caption=p["caption"], **label)   # Meta takes the label here only, not on each picture
    meta.ready(c)
    return c

def labelled(mid):
    try:
        return meta.get(mid, fields="is_ai_generated").get("is_ai_generated") is True
    except meta.MetaError:
        return False

def main(now=None):
    now, cfg = now or datetime.datetime.now(UTC), gate.settings()
    if not cfg["private_loaded"]:
        print("the private folder isn't connected, so nothing can go out")
        return 0
    led, uid = load(), os.environ["IG_USER_ID"]
    got = pick(led, cfg, now)
    if not got:
        print("nothing to post")
        return 0
    folder, p, mark = got
    lead = p.get("cover") or p["media"][0]
    e = {"id": p["id"], "format": p["format"], "pillar": p["pillar"], "stage": p["stage"], "bet": p["bet"], "tags": p["tags"], "at": now.isoformat(),
         "template": p["template"], "angle": p["angle"], "kind": p.get("kind"), "forecasts": p.get("forecasts") or [], "ai_label": bool((p.get("ai") or {}).get("label")),
         "seconds": round(float(gate._probe(os.path.join(folder, p["media"][0]))["format"]["duration"]), 1) if "reel" in p["format"] else 0,
         "state": "preparing", "fingerprint": mark, "picture": gate.picture_hash(os.path.join(folder, lead)),
         "hook_key": re.sub(r"\W+", " ", p["hook"].lower()).strip()}
    asked = False
    try:
        cid = send(p, folder, uid, cfg, mark)
        e["state"] = "started"
        led["posts"][p["id"]] = e
        save(led, f"v2: about to post {p['id']}")
        asked = True
        e["media_id"] = meta.post(f"{uid}/media_publish", creation_id=cid)["id"]
        e["state"] = "posted"
        print(f"POSTED {p['id']} as {e['media_id']}")
        if e["ai_label"] and not labelled(e["media_id"]):
            led["stopped_until"], led["stopped_why"] = now.isoformat(), f"{p['id']} went out but the AI label can't be seen on it. Add it in the app"
    except Exception as x:
        # nothing reached Instagram unless we asked it to publish
        e["error"] = str(x)[:400]
        e["state"] = "unsure, check Instagram" if asked and getattr(x, "status", 500) >= 500 else "failed"
        led["posts"][p["id"]] = e
        if isinstance(x, meta.MetaError) and x.stop:
            led["stopped_until"] = (now + datetime.timedelta(hours=cfg["hold_after_block_hours"])).isoformat()
            led["stopped_why"] = str(x)[:300]
        tell(f"FAILED {p['id']}", str(x))
    save(led, f"v2: {e['state']} {p['id']}")
    return 0 if e["state"] == "posted" else 1

if __name__ == "__main__":
    sys.exit(main())
