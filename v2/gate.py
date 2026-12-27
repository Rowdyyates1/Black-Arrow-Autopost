#!/usr/bin/env python3
"""The quality gate. A post goes out only if every check passes.

Hold: never goes out like that. Flag: a style rule, goes out only if the second reviewer
writes down why it is fine ("flags_ok" in the review).

The two reviews and any approval are tied to a fingerprint of the whole post: words, media,
labels, sources, captions and sound check. Change one byte and it has to be reviewed and
approved again.

    python v2/gate.py <post folder>      prints what failed, exit code 1 on any failure
"""
import datetime, glob, hashlib, json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import copy_rules, cuts, look

HERE = os.path.dirname(os.path.abspath(__file__))
# Queue, results, plan and client names live here. This repo is public, so the folder is never committed to it.
PRIVATE = os.environ.get("POSTER_PRIVATE") or os.path.join(HERE, "private")
PILLARS = {"top": {"unaware", "problem"}, "middle": {"problem", "solution"},
           "value": {"unaware", "problem", "solution"},
           "bottom": {"product", "most"}, "appreciation": {"unaware", "problem", "solution", "product", "most"}}
FORMATS = {"trial_reel", "reel", "carousel", "image"}
BETS = ("proven", "remix", "wild", "holdout")
TAGS = ("pillar", "stage", "desire", "hook", "next_step")
LOOKS = ("hands_and_bodies", "faces", "text_spelled_right", "nothing_warped", "no_flicker_or_jumps",
         "nothing_unsafe_or_offensive", "no_real_person_or_brand", "on_brand", "would_not_embarrass_us", "audio_ok",
         "original_no_watermark", "ai_label_right", "nothing_invented", "no_private_details_in_background",
         "starts_on_the_thing", "one_idea")
AI_LOOKS = ("hands", "teeth", "eyes", "text", "shadows", "motion")
JOKE_LOOKS = ("no_target", "no_patients_or_clients", "point_survives_a_flop")

HYPE = r"\b(game.?chang\w*|unlock|supercharge|skyrocket|crush(ing)? it|revolutioni[sz]\w*|next level|secret sauce|elevate your|dominate)\b"
PROMISE = [r"\bguarantee\w*", r"\b(double|triple|10x|5x|3x)\b", r"\byou('ll| will) (get|make|earn|book|close|see)\b",
           r"\b\w+ (new |more |extra )?(clients|patients|leads|customers|cases|calls|jobs|bookings) (a|per|every|each) (day|week|month|year)\b",
           r"\brisk.?free\b", r"\bno risk\b", r"\bproven to\b", r"\bfill your (calendar|schedule|books?|waiting room|pipeline)\b",
           r"\bwe('ll| will|\u2019ll) (get|bring|fill|grow|book|double|win) (you|your)\b", r"\bgrow your (revenue|practice|firm|business) by\b"]
UNPROFESSIONAL = r"\b(bro|bruh|lol|lmao|insane|crazy|hustle|grind(ing)?|hack(s|ed)?|cheat code|(six|seven|6|7).?figures?|make money|get rich|literally|fire|sus|slay|no cap)\b"
EMOJI = "[\U0001F000-\U0001FAFF\u2600-\u27BF]"
DISCOUNT = r"(\b\d+ ?% off\b|\bdiscount\w*|\bon sale\b|\bpromo code\b|\bcoupon\b|\bhalf price\b|\bfree trial\b)"
SCARCE = r"\b(only|last|just) \w+ (spots?|seats?|places?|openings?) (left|remaining|available)\b|\b(ends|closes) (today|tonight|soon)\b"
NUMWORD = r"\b(one|two|three|four|five|six|seven|eight|nine) (in|out of) (two|three|four|five|six|seven|eight|nine|ten)\b|\b(half|most|majority) of\b"
PERSON = [(r"[\w.+-]+@[\w-]+\.\w+", "an email address"), (r"(?<!\d)(\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\d)", "a phone number")]


def settings():
    with open(os.path.join(HERE, "settings.json")) as f:
        cfg = json.load(f)
    f = os.path.join(PRIVATE, "private.json")
    cfg.update(client_words=[], approved_client_names=[], banned_phrases=[], private_loaded=os.path.exists(f))
    if cfg["private_loaded"]:
        with open(f) as f:
            cfg.update(json.load(f))
    return cfg

def load(folder):
    with open(os.path.join(folder, "post.json")) as f:
        return json.load(f)

def files(post):
    return list(post.get("media") or []) + ([post["cover"]] if post.get("cover") else [])

def extras(folder):
    return [n for n in ("captions.json", "sound.json") if os.path.exists(os.path.join(folder, n))]

def fingerprint(folder, post):
    h = hashlib.sha256()
    keep = {k: v for k, v in post.items() if k not in ("id", "reviews", "approval", "forecasts")}
    h.update(json.dumps(keep, ensure_ascii=False, sort_keys=True).encode())
    for n in files(post) + extras(folder):
        h.update(b"\0" + n.encode() + b"\0")
        with open(os.path.join(folder, n), "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    return h.hexdigest()

def side(folder, name):
    """captions.json or sound.json, or nothing."""
    f = os.path.join(folder, name)
    if not os.path.exists(f):
        return None
    with open(f) as f:
        return json.load(f)

def caption_lines(folder):
    c = side(folder, "captions.json")
    return (c.get("lines") if isinstance(c, dict) else c) or []

def shown(folder, post):
    """Everything a viewer reads."""
    return "\n".join([post.get("caption") or ""] + list(post.get("on_screen") or []) + list(post.get("slides") or [])
                     + [c["text"].replace("\n", " ") for c in caption_lines(folder)])

def _run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.stdout, p.stderr


def _recent(day, today, limit):
    try:
        return 0 <= (today - datetime.date.fromisoformat(str(day))).days <= limit
    except ValueError:
        return False

def check_tags(post, cfg):
    bad = []
    for t in TAGS:
        if not str(post.get(t) or "").strip():
            bad.append(f"missing tag: {t}")
    if post.get("format") not in FORMATS:
        bad.append(f"unknown format: {post.get('format')}")
    p, s = post.get("pillar"), post.get("stage")
    if p not in PILLARS:
        bad.append(f"unknown pillar: {p}")
    elif not isinstance(s, str) or s not in PILLARS[p]:
        bad.append(f"stage '{s}' does not belong in '{p}' (one stage only)")
    if post.get("bet") not in BETS:
        bad.append("not marked as one of: " + ", ".join(BETS))
    if len(str(post.get("sent_by_to") or "").split()) < 5:
        bad.append("doesn't say who would send this to whom")
    if post.get("origin") not in ("original", "remade") or (post.get("origin") == "remade" and len(str(post.get("what_changed") or "")) < 20):
        bad.append("doesn't say it's original, or what was changed to make it ours")
    for t in ("template", "angle"):
        if not str(post.get(t) or "").strip():
            bad.append(f"no '{t}' on file, so we couldn't rest it")
    scores = {f.get("run"): f.get("score") for f in post.get("forecasts") or [] if isinstance(f.get("score"), (int, float)) and 0 <= f["score"] <= 100}
    if len(scores) < cfg["forecasts_needed"]:
        bad.append(f"has {len(scores)} separate forecasts, needs {cfg['forecasts_needed']}")
    for t in ("hook_style", "topic", "look"):
        if not (post.get("tags") or {}).get(t):
            bad.append(f"no '{t}' tag, so we couldn't learn from it")
    if post.get("format") == "trial_reel" and p != "top":
        bad.append("trial reels are for the top pillar only")
    if p == "value" and len(post.get("teaches") or []) < 3:
        bad.append("a value post has to teach at least three things, listed under 'teaches'")
    if post.get("process") and post["process"] not in cfg["approved_process_names"]:
        bad.append(f"process name not approved yet: {post['process']}")
    return bad

def check_words(post, cfg, today, written=None, spoken=""):
    bad, cap = [], post.get("caption") or ""
    text = (written if written is not None else "\n".join([cap] + list(post.get("on_screen") or []) + list(post.get("slides") or []))) + "\n" + spoken
    low = text.lower()
    if not cap.strip():
        bad.append("no caption")
    if len(cap) > 2200:
        bad.append("caption is over 2,200 characters")
    if len(re.findall(r"#\w+", cap)) > 5:
        bad.append("more than 5 hashtags")
    if re.search("[\u2014\u2013]", text):
        bad.append("has an em or en dash")
    if re.search("\ufffd|lorem ipsum|\\{\\{|\\bTODO\\b|\\[insert", text, re.I):
        bad.append("has placeholder or broken text")
    if text.count("!") > 1:
        bad.append("too many exclamation points")
    if re.search(EMOJI, text):
        bad.append("has an emoji")
    for rx, why in [(UNPROFESSIONAL, "a word a lawyer or doctor would wince at"), (HYPE, "hype words"), (DISCOUNT, "a discount"), (SCARCE, "a scarcity claim")]:
        m = re.search(rx, low)
        if m:
            bad.append(f"has {why}: '{m.group(0)}'")
    for rx in PROMISE:
        m = re.search(rx, low)
        if m:
            bad.append(f"could read as promising results: '{m.group(0)}'")
    for rx, why in PERSON:
        if re.search(rx, text):
            bad.append(f"shows {why}")
    if not cfg["private_loaded"]:
        bad.append("the private list of client names isn't loaded, so nothing can be cleared")
    if any(w.lower() in low for w in cfg["banned_phrases"]):
        bad.append("uses a phrase that isn't approved")
    named = [w for w in cfg["client_words"] if w.lower() in low]
    if named and not all(w.lower() in [n.lower() for n in cfg["approved_client_names"]] for w in named):
        bad.append(f"names a client without written OK: {named[0]}")
    if post.get("uses_client_result") and not (post.get("client_ok") or {}).get("where"):
        bad.append("uses a client's result with no record of their written OK")
    if post.get("pillar") in ("top", "value") and any(w in low for w in cfg["brand_words"]):
        bad.append(f"{post['pillar']} posts can't name us in the words")
    if post.get("pillar") == "value" and re.search(r"\b(book (a|your)|dm us|message us|work with us|hire us|sign up)\b", low):
        bad.append("value posts teach, they don't pitch")
    asks = re.search(r"\b(comment|reply|dm|send|message)\b[^.\n]{0,40}?\b([A-Z]{3,})\b", text, re.I) if re.search(r"\b[A-Z]{3,}\b", text) else None
    word = (post.get("keyword") or {}).get("word")
    if word or (asks and asks.group(2).isupper()):
        live = cfg["live_keywords"].get(word) or {}
        if not live:
            bad.append(f"asks people for a keyword that isn't switched on: {word or asks.group(2)}")
        elif not live.get("delivers") or not _recent(live.get("tested_on"), today, cfg["keyword_test_max_age_days"]):
            bad.append(f"nobody has tested lately that {word} really delivers")
        elif word not in text:
            bad.append(f"the keyword {word} isn't in the post")
        if not (post.get("tags") or {}).get("offer"):
            bad.append("keyword posts need an 'offer' tag")
    # every figure needs a source somebody opened
    claims = post.get("claims") or []
    covered = " | ".join(str(c.get("text", "")).lower() for c in claims)
    ok_plain = [str(x).lower() for x in post.get("plain_numbers") or []]
    figures = [m.group(0) for m in re.finditer(r"\$?\d[\d,.]*\d ?%?|\$?\d ?%?", re.sub(r"#\w+", "", low))]
    figures += [m.group(0) for m in re.finditer(NUMWORD, low)]
    for f in figures:
        f = f.strip().rstrip(".,")
        if f not in covered and f not in ok_plain:
            bad.append(f"figure with no source: '{f}'")
    for c in claims:
        name = c.get("text") or "claim"
        if not re.match(r"https://", c.get("source_url") or ""):
            bad.append(f"'{name}' has no source link")
        if not (c.get("source_says") or "").strip():
            bad.append(f"'{name}' has no note of what the source says")
        if not str(c.get("period") or "").strip():
            bad.append(f"'{name}' doesn't say what time period it covers")
        try:
            age = (today - datetime.date.fromisoformat(c.get("opened_on"))).days
            if age < 0 or age > cfg["source_max_age_days"]:
                bad.append(f"'{name}' source was not opened recently")
        except (TypeError, ValueError):
            bad.append(f"'{name}' has no date the source was opened")
    return bad

def _probe(path):
    out, _ = _run("ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path)
    return json.loads(out or "{}")

def check_video(path):
    bad, info = [], _probe(path)
    st = info.get("streams") or []
    v = next((s for s in st if s.get("codec_type") == "video"), None)
    a = next((s for s in st if s.get("codec_type") == "audio"), None)
    if not v:
        return ["the video can't be read"]
    dur = float(info["format"].get("duration", 0))
    if (v["width"], v["height"]) != (1080, 1920):
        bad.append(f"video is {v['width']}x{v['height']}, needs 1080x1920")
    if v.get("codec_name") not in ("h264", "hevc") or v.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        bad.append("video format Instagram may refuse")
    n, d = (v.get("avg_frame_rate") or "0/1").split("/")
    fps = float(n) / max(1.0, float(d))
    if not 23 <= fps <= 60:
        bad.append(f"frame rate is {fps:.1f}")
    if not 3 <= dur <= 180:
        bad.append(f"video is {dur:.1f} seconds, needs 3 to 180")
    if int(info["format"].get("size", 0)) > 95_000_000:
        bad.append("video file is over 95 MB")
    _, err = _run("ffmpeg", "-hide_banner", "-i", path, "-vf", "blackdetect=d=0.4:pix_th=0.06", "-an", "-f", "null", "-")
    if "black_start" in err:
        bad.append("has a stretch of black frames")
    _, err = _run("ffmpeg", "-hide_banner", "-i", path, "-vf", "freezedetect=n=-60dB:d=2.5", "-an", "-f", "null", "-")
    if "freeze_start" in err:
        bad.append("the picture freezes")
    if not a:
        bad.append("no sound track")
    else:
        if a.get("codec_name") != "aac" or int(a.get("sample_rate", 0)) > 48000:
            bad.append("sound format Instagram may refuse")
        _, err = _run("ffmpeg", "-hide_banner", "-i", path, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-")
        tail = err[err.rfind("Summary:"):]
        i, p = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", tail), re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
        i, p = (float(x.group(1)) if x else float("-inf") for x in (i, p))
        if not -16 <= i <= -13:
            bad.append(f"loudness is {i} LUFS, needs -16 to -13")
        if p > -1.0:
            bad.append(f"sound peaks at {p} dB and may distort")
    return bad

def check_image(path, sizes):
    from PIL import Image, ImageStat
    try:
        im = Image.open(path); im.load()
    except Exception:
        return [f"{os.path.basename(path)} can't be opened"]
    bad, n = [], os.path.basename(path)
    if im.format != "JPEG":
        bad.append(f"{n} is not a JPEG")
    if im.size not in sizes:
        bad.append(f"{n} is {im.size[0]}x{im.size[1]}")
    if os.path.getsize(path) > 8_000_000:
        bad.append(f"{n} is over 8 MB")
    if max(ImageStat.Stat(im.convert("L")).stddev) < 2:
        bad.append(f"{n} looks blank")
    return bad

def picture_hash(path):
    from PIL import Image
    im = Image.open(path).convert("L").resize((17, 16))
    px = list(im.tobytes())
    return "".join("1" if px[r * 17 + c] > px[r * 17 + c + 1] else "0" for r in range(16) for c in range(16))

def check_media(folder, post):
    bad, fmt, media = [], post.get("format"), post.get("media") or []
    for n in files(post):
        if os.path.basename(n) != n:
            return [f"media must sit in the post's own folder: {n}"]
        if not os.path.exists(os.path.join(folder, n)):
            return [f"missing file: {n}"]
    if fmt in ("trial_reel", "reel"):
        if len(media) != 1:
            return ["a reel needs exactly one video"]
        bad += check_video(os.path.join(folder, media[0]))
        if not post.get("cover"):
            bad.append("no cover picture")
        else:
            bad += check_image(os.path.join(folder, post["cover"]), {(1080, 1920)})
        if (post.get("audio") or {}).get("source") not in ("epidemic", "original"):
            bad.append("no record of where the sound came from")
    else:
        lo, hi = (2, 10) if fmt == "carousel" else (1, 1)
        if not lo <= len(media) <= hi:
            bad.append(f"{fmt} has {len(media)} pictures")
        for n in media:
            bad += check_image(os.path.join(folder, n), {(1080, 1350)})
    return bad

def check_repeats(folder, post, ledger, cfg=None, today=None):
    """Never the same picture twice. Same hook, layout or angle only after a rest."""
    bad, rest = [], (cfg or settings())["learning"]["rest_days"]
    key = lambda t: re.sub(r"\W+", " ", str(t or "").lower()).strip()
    lead = post.get("cover") or (post.get("media") or [None])[0]
    ph = picture_hash(os.path.join(folder, lead)) if lead and os.path.exists(os.path.join(folder, lead)) else None
    for e in ledger.get("posts", {}).values():
        if e.get("id") == post.get("id"):
            continue
        age = (today - datetime.datetime.fromisoformat(e["at"]).date()).days if today and e.get("at") else 0
        for t, old in (("hook", e.get("hook_key")), ("template", key(e.get("template"))), ("angle", key(e.get("angle")))):
            if key(post.get(t)) and key(post.get(t)) == old and age < rest[t]:
                bad.append(f"same {t} as {e['id']}, needs {rest[t]} days of rest")
        if ph and e.get("picture") and sum(a != b for a, b in zip(ph, e["picture"])) <= 10:
            bad.append(f"looks the same as {e['id']}")
    if post.get("bet") == "wild":
        if post.get("format") != "trial_reel":
            bad.append("wild cards go out as trial reels only")
        past = {(t, v) for e in ledger.get("posts", {}).values() for t, v in (e.get("tags") or {}).items()}
        if past and all((t, v) in past for t, v in (post.get("tags") or {}).items() if t != "offer"):
            bad.append("marked wild but nothing in it is new")
    return bad

def check_craft(folder, post, cfg):
    """Pictures, pacing, captions and sound, measured from the finished files."""
    if post.get("format") not in ("reel", "trial_reel"):
        return look.check_stills(folder, post)
    path = os.path.join(folder, post["media"][0])
    info = _probe(path)
    v = next(s for s in info["streams"] if s.get("codec_type") == "video")
    n, d = (v.get("avg_frame_rate") or "30/1").split("/")
    dur, fps = float(info["format"]["duration"]), float(n) / max(1.0, float(d))
    snd, lines = side(folder, "sound.json") or {}, caption_lines(folder)
    said = snd.get("words") or []
    changes = [c for c in cuts.shot_changes(path, post.get("cuts") or []) if c < dur - 0.1]
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return (look.check_video(path, post, dur, lines, cfg["brand_words"]) + cuts.check_pace(post, dur, changes, said)
            + cuts.check_captions(post, lines, said, fps, changes, cfg["known_terms"])
            + cuts.check_sound(post, h.hexdigest(), snd, cuts.samples(path), changes))

def check_reviews(post, mark, flags=()):
    bad, seen = [], {}
    for r in post.get("reviews") or []:
        if r.get("fingerprint") == mark:
            seen[r.get("by")] = r
    for who in ("maker", "checker"):
        r = seen.get(who)
        if not r:
            bad.append(f"no {who} review of this exact version")
            continue
        for k in LOOKS:
            if (r.get("checks") or {}).get(k) is not True:
                bad.append(f"{who} did not pass: {k}")
        if len((r.get("saw") or "").strip()) < 40:
            bad.append(f"{who} review doesn't say what was actually seen")
    c = seen.get("checker") or {}
    if post.get("format") in ("reel", "trial_reel") and c and not isinstance(c.get("paid_at"), (int, float)):
        bad.append("checker didn't say at what second the promise is paid")
    if set((post.get("ai") or {}).get("used_for") or []) & {"image", "video", "person"} and c:
        a = c.get("ai_check") or {}
        if any(a.get(k) is not True for k in AI_LOOKS) or (a.get("zoom") or 0) < 200 or (a.get("seconds") or 0) < 20:
            bad.append("checker hasn't done the close look for AI mistakes: every part, at 200% zoom, for 20 seconds")
    if post.get("humor") and c and any((c.get("joke") or {}).get(k) is not True for k in JOKE_LOOKS):
        bad.append("checker didn't clear the joke")
    for rule, why in flags:
        if len(str((c.get("flags_ok") or {}).get(rule[1:]) or "").strip()) < 20:
            bad.append(f"{why} [flag {rule[1:]}: fix it, or the checker writes why it's fine]")
    if len(seen) == 2 and seen["maker"].get("run") == seen["checker"].get("run"):
        bad.append("the same run made it and checked it")
    return bad

def check_permission(post, mark, cfg):
    if post.get("format") == "trial_reel":
        return [] if cfg["trial_reels_on"] else ["trial reels are switched off"]
    bad = [] if cfg["page_posts_on"] else ["page posts are switched off"]
    a = post.get("approval") or {}
    if a.get("by") != cfg["approver"] or a.get("fingerprint") != mark or not a.get("where"):
        bad.append(f"{cfg['approver']} has not approved this exact version")
    return bad

def run(folder, ledger=None, cfg=None, today=None, permission=True):
    cfg, today = cfg or settings(), today or datetime.date.today()
    post = load(folder)
    post.setdefault("id", os.path.basename(os.path.abspath(folder)))
    if post.get("format") == "image" and not post.get("slides"):
        post["slides"] = ["\n".join(post.get("on_screen") or [])]
    media = check_media(folder, post)
    if any(m.startswith(("missing file", "media must")) for m in media):
        return check_tags(post, cfg) + check_words(post, cfg, today) + media, None
    written, spoken = shown(folder, post), (side(folder, "sound.json") or {}).get("text") or ""
    bad = check_tags(post, cfg) + check_words(post, cfg, today, written, spoken) + media
    found = copy_rules.check(post, cfg, written, spoken) + copy_rules.check_proof(post, cfg, written) + look.check_ai(folder, post, files(post))
    if post.get("format") in FORMATS and not any("can't be" in m or "needs exactly one" in m for m in media):
        found += check_craft(folder, post, cfg)
    bad += [why for rule, why in found if not rule.startswith("?")]
    mark = fingerprint(folder, load(folder))
    bad += check_repeats(folder, post, ledger or {}, cfg, today) + check_reviews(post, mark, [f for f in found if f[0].startswith("?")])
    if permission:
        bad += check_permission(post, mark, cfg)
    return bad, mark

if __name__ == "__main__":
    fails = 0
    for d in sys.argv[1:] or sorted(glob.glob(os.path.join(PRIVATE, "queue", "*"))):
        if not os.path.isdir(d):
            continue
        bad, mark = run(d)
        fails += bool(bad)
        print(("HOLD " if bad else "PASS ") + os.path.basename(d.rstrip("/")) + f"  {str(mark)[:12]}")
        for b in bad if not os.environ.get("GITHUB_ACTIONS") else [f"{len(bad)} reasons, run it on your own computer to read them"] * bool(bad):
            print("   - " + b)             # the run log on GitHub is public too
    sys.exit(1 if fails else 0)
