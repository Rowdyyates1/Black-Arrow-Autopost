#!/usr/bin/env python3
"""The quality gate. A post goes out only if every check passes.

Two people-style reviews and any approval are tied to a fingerprint of the exact
caption, on screen words and media. Change one byte and the post has to be
reviewed and approved again.

    python v2/gate.py v2/queue/<post>      prints what failed, exit code 1 on any failure
"""
import datetime, glob, hashlib, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
PILLARS = {"top": {"unaware", "problem"}, "middle": {"problem", "solution"},
           "value": {"unaware", "problem", "solution"},
           "bottom": {"product", "most"}, "appreciation": {"unaware", "problem", "solution", "product", "most"}}
FORMATS = {"trial_reel", "reel", "carousel", "image"}
TAGS = ("pillar", "stage", "desire", "hook", "next_step")
LOOKS = ("hands_and_bodies", "faces", "text_spelled_right", "nothing_warped", "no_flicker_or_jumps",
         "nothing_unsafe_or_offensive", "no_real_person_or_brand", "on_brand", "would_not_embarrass_us", "audio_ok")

HYPE = r"\b(game.?chang\w*|unlock|supercharge|skyrocket|crush(ing)? it|revolutioni[sz]\w*|next level|secret sauce|elevate your|dominate)\b"
PROMISE = [r"\bguarantee\w*", r"\b(double|triple|10x|5x|3x)\b", r"\byou('ll| will) (get|make|earn|book|close|see)\b",
           r"\b\w+ (new |more |extra )?(clients|patients|leads|customers|cases|calls|jobs|bookings) (a|per|every|each) (day|week|month|year)\b",
           r"\brisk.?free\b", r"\bno risk\b", r"\bproven to\b"]
UNPROFESSIONAL = r"\b(bro|bruh|lol|lmao|insane|crazy|hustle|grind(ing)?|hack(s|ed)?|cheat code|(six|seven|6|7).?figures?|make money|get rich|literally|fire|sus|slay|no cap)\b"
EMOJI = "[\U0001F000-\U0001FAFF\u2600-\u27BF]"
DISCOUNT = r"(\b\d+ ?% off\b|\bdiscount\w*|\bon sale\b|\bpromo code\b|\bcoupon\b|\bhalf price\b|\bfree trial\b)"
SCARCE = r"\b(only|last|just) \w+ (spots?|seats?|places?|openings?) (left|remaining|available)\b|\b(ends|closes) (today|tonight|soon)\b"
NUMWORD = r"\b(one|two|three|four|five|six|seven|eight|nine) (in|out of) (two|three|four|five|six|seven|eight|nine|ten)\b|\b(half|most|majority) of\b"
PERSON = [(r"[\w.+-]+@[\w-]+\.\w+", "an email address"), (r"(?<!\d)(\+?1[ .-]?)?\(?\d{3}\)?[ .-]?\d{3}[ .-]?\d{4}(?!\d)", "a phone number")]


def settings():
    with open(os.path.join(HERE, "settings.json")) as f:
        return json.load(f)

def load(folder):
    with open(os.path.join(folder, "post.json")) as f:
        return json.load(f)

def files(post):
    return list(post.get("media") or []) + ([post["cover"]] if post.get("cover") else [])

def fingerprint(folder, post):
    h = hashlib.sha256()
    h.update(json.dumps([post.get("caption", ""), post.get("on_screen", []), post.get("format"), files(post)],
                        ensure_ascii=False).encode())
    for n in files(post):
        with open(os.path.join(folder, n), "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    return h.hexdigest()

def _run(*cmd):
    p = subprocess.run(cmd, capture_output=True, text=True)
    return p.stdout, p.stderr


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
    if post.get("bet") not in ("proven", "remix", "wild"):
        bad.append("not marked proven, remix or wild")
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

def check_words(post, cfg, today):
    bad, cap = [], post.get("caption") or ""
    text = "\n".join([cap] + list(post.get("on_screen") or []))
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
    named = [w for w in cfg["client_words"] if w in low]
    if named and not all(w in [n.lower() for n in cfg["approved_client_names"]] for w in named):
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
        if word not in cfg["live_keywords"]:
            bad.append(f"asks people for a keyword that isn't switched on: {word or asks.group(2)}")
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
    if not 3 <= dur <= 90:
        bad.append(f"video is {dur:.1f} seconds, needs 3 to 90")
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
        if not -17 <= i <= -12:
            bad.append(f"loudness is {i} LUFS, needs -17 to -12")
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

def check_repeats(folder, post, ledger):
    bad = []
    hook = re.sub(r"\W+", " ", (post.get("hook") or "").lower()).strip()
    lead = post.get("cover") or (post.get("media") or [None])[0]
    ph = picture_hash(os.path.join(folder, lead)) if lead and os.path.exists(os.path.join(folder, lead)) else None
    for e in ledger.get("posts", {}).values():
        if e.get("id") == post.get("id"):
            continue
        if hook and hook == e.get("hook_key"):
            bad.append(f"same hook as {e['id']}")
        if ph and e.get("picture") and sum(a != b for a, b in zip(ph, e["picture"])) <= 10:
            bad.append(f"looks the same as {e['id']}")
    if post.get("bet") == "wild":
        past = {(t, v) for e in ledger.get("posts", {}).values() for t, v in (e.get("tags") or {}).items()}
        if past and all((t, v) in past for t, v in (post.get("tags") or {}).items() if t != "offer"):
            bad.append("marked wild but nothing in it is new")
    return bad

def check_reviews(post, mark):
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
    bad = check_tags(post, cfg) + check_words(post, cfg, today)
    media = check_media(folder, post)
    bad += media
    if any(m.startswith(("missing file", "media must")) for m in media):
        return bad, None
    mark = fingerprint(folder, post)
    bad += check_repeats(folder, post, ledger or {}) + check_reviews(post, mark)
    if permission:
        bad += check_permission(post, mark, cfg)
    return bad, mark

if __name__ == "__main__":
    fails = 0
    for d in sys.argv[1:] or sorted(glob.glob(os.path.join(HERE, "queue", "*"))):
        if not os.path.isdir(d):
            continue
        bad, mark = run(d)
        fails += bool(bad)
        print(("HOLD " if bad else "PASS ") + os.path.basename(d.rstrip("/")) + f"  {str(mark)[:12]}")
        for b in bad:
            print("   - " + b)
    sys.exit(1 if fails else 0)
