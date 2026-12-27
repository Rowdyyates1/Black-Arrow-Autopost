"""Reads the finished picture the way a viewer would: finds the words, their size, contrast and place.

Needs tesseract (free text reader), ffmpeg, Pillow and numpy.
"""
import concurrent.futures, csv, difflib, io, os, re, subprocess, tempfile
import numpy as np
from PIL import Image

SAFE_X, SAFE_Y = (0.06, 0.94), (0.14, 0.65)          # all text in a reel
CAPTION_X = (130 / 1080, 945 / 1080)                 # captions also stay clear of the buttons
AI_MARKS = (b"trainedAlgorithmicMedia", b"c2pa.ai", b"compositeWithTrainedAlgorithmicMedia")
norm = lambda w: re.sub(r"[^a-z0-9]", "", w.lower())
tokens = lambda t: [x for x in (norm(w) for w in re.split(r"[\s/\u2019'-]+", t or "")) if x]


def _tess(im):
    b = io.BytesIO(); im.save(b, "PNG", compress_level=1)
    p = subprocess.run(["tesseract", "-", "-", "--psm", "11", "tsv"], input=b.getvalue(), capture_output=True,
                       env={**os.environ, "OMP_THREAD_LIMIT": "1"})
    if p.returncode:
        raise RuntimeError("the text reader failed: " + p.stderr.decode("utf-8", "ignore")[-200:])
    out = []
    for r in csv.DictReader(io.StringIO(p.stdout.decode("utf-8", "ignore")), delimiter="\t", quoting=csv.QUOTE_NONE):
        t, c = (r.get("text") or "").strip(), float(r.get("conf") or -1)
        if c >= 55 and norm(t):
            out.append(dict(t=t, conf=c, x=int(r["left"]), y=int(r["top"]), w=int(r["width"]), h=int(r["height"]),
                            line=(r["block_num"], r["par_num"], r["line_num"])))
    return out

def read_words(im, passes=("plain",)):
    """Words on a picture. The 'white' pass finds white captions over a busy shot."""
    got = _tess(im)
    if "white" in passes:
        a = np.asarray(im.convert("RGB")).min(axis=2)
        for w in _tess(Image.fromarray(np.where(a > 215, 0, 255).astype(np.uint8))):
            same = [g for g in got if abs(g["x"] - w["x"]) < 20 and abs(g["y"] - w["y"]) < 20]
            if not same:
                got.append(w)
            elif w["conf"] > same[0]["conf"]:
                same[0].update(w)
    return got

def type_size(w):
    """Font size in px, worked out from the height of the ink."""
    t = w["t"]
    up, down = bool(re.search(r"[A-Z0-9bdfhklt]", t)), bool(re.search(r"[gjpqy]", t))
    return w["h"] / {(1, 1): 0.94, (1, 0): 0.73, (0, 1): 0.74, (0, 0): 0.53}[up, down]

def _light(a):
    c = a.astype(np.float64) / 255
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return c @ np.array([0.2126, 0.7152, 0.0722])

def contrast(a, w):
    """(ratio, dark background?) for one word."""
    H, W = a.shape[:2]
    x0, y0, x1, y1 = max(0, w["x"] - 8), max(0, w["y"] - 8), min(W, w["x"] + w["w"] + 8), min(H, w["y"] + w["h"] + 8)
    L = _light(a[y0:y1, x0:x1])
    ring = np.ones(L.shape, bool); ring[4:-4, 4:-4] = False
    bg = float(np.median(L[ring]))
    d = np.abs(L - bg)
    ink = float(np.median(L[d >= 0.8 * np.percentile(d, 97)]))
    hi, lo = max(bg, ink), min(bg, ink)
    return (hi + 0.05) / (lo + 0.05), bg < 0.18 and ink > bg

def black_screen_text(a, ws):
    """True when the picture is only words on black."""
    L = a.max(axis=2)
    if (L < 28).mean() < 0.80:
        return False
    m = np.zeros(L.shape, bool)
    for w in ws:
        m[max(0, w["y"] - 14):w["y"] + w["h"] + 14, max(0, w["x"] - 14):w["x"] + w["w"] + 14] = True
    lit = L >= 60
    return bool(ws) and lit.sum() > 0 and (lit & m).sum() / lit.sum() > 0.6

def borders(frames):
    """Bars around the picture: a flat edge strip that ends in a hard line right across, in most frames."""
    hits = {"top and bottom": 0, "side": 0}
    for a in frames:
        g = a.astype(np.int16).mean(axis=2)
        for name, m in (("top and bottom", g), ("side", g.T)):
            def bar(m):
                n = 0
                while n < len(m) // 2 and m[n].std() < 3 and abs(m[n].mean() - m[0].mean()) < 4:
                    n += 1
                if n < 0.03 * len(m) or n + 3 >= len(m) // 2:
                    return False
                return (np.abs(m[n + 2] - m[n - 1]) > 18).mean() > 0.7
            hits[name] += bar(m) and bar(m[::-1])
    return [k for k, v in hits.items() if frames and v >= 0.6 * len(frames)]

def match(want, got):
    """(share found, words not found, near misses that look like a spelling slip)"""
    want, got = [w for w in want if len(w) > 2], [g for g in got if len(g) > 2]
    missing, odd, pool = [], [], set(got)
    joined = "".join(got)
    for w in sorted(set(want)):
        if w in pool or w in joined:
            continue
        near = difflib.get_close_matches(w, pool, 1, 0.8)
        (odd if near and len(w) > 4 else missing).append((w, near[0]) if near and len(w) > 4 else w)
    n = len(set(want)) or 1
    return 1 - len(missing) / n, missing, odd


def check_stills(folder, post):
    """Pictures and carousel slides."""
    bad, media, slides = [], post.get("media") or [], post.get("slides") or []
    if len(slides) != len(media):
        return [("slides", f"lists words for {len(slides)} pictures but has {len(media)}")]
    small = tokens(" ".join(post.get("small_print") or []))
    if len(post.get("small_print") or []) > 3 or len(small) > 30:
        bad.append(("?type_size", "too much small print"))
    for i, (n, said) in enumerate(zip(media, slides), 1):
        im = Image.open(os.path.join(folder, n)).convert("RGB"); a = np.asarray(im)
        ws = read_words(im, ("plain", "white"))
        share, missing, odd = match(tokens(said), [t for w in ws for t in tokens(w["t"])])
        if missing and share < 0.9:
            bad.append((f"?unreadable_{i}", f"picture {i}: can't read these words on it: {', '.join(missing[:6])}"))
        if odd:
            bad.append((f"?spelling_{i}", f"picture {i}: reads '{odd[0][1]}' where the plan says '{odd[0][0]}'"))
        listed = set(tokens(said)) | set(small) | set(tokens(" ".join(post.get("in_scene") or [])))
        extra = sorted({norm(w["t"]) for w in ws if w["conf"] > 85 and len(norm(w["t"])) > 3 and norm(w["t"]).isalpha()
                        and not difflib.get_close_matches(norm(w["t"]), listed, 1, 0.75)})
        if extra:
            bad.append((f"?unlisted_{i}", f"picture {i}: has words nobody listed: {', '.join(extra[:6])}"))
        mine = [w for w in ws if w["conf"] > 70 and difflib.get_close_matches(norm(w["t"]), listed, 1, 0.85)]
        body = [w for w in mine if norm(w["t"]) not in small]
        if body:
            lines = {}
            for w in body:
                lines.setdefault(w["line"], []).append(type_size(w))
            sizes = [float(np.median(v)) for v in lines.values()]
            if min(sizes) < 36:                       # 40 px, with room for measuring error
                bad.append((f"?type_size_{i}", f"picture {i}: text of about {min(sizes):.0f} px, 40 is the least"))
            if max(sizes) < 65:                       # 72 px, same
                bad.append((f"?headline_size_{i}", f"picture {i}: biggest text is about {max(sizes):.0f} px, a headline needs 72"))
        weak = [(r, w["t"]) for w in mine for r, _ in [contrast(a, w)] if r < (3 if type_size(w) >= 65 else 4.5)]
        if weak:
            r, t = min(weak)
            bad.append(("contrast", f"picture {i}: '{t}' is too faint to read ({r:.1f} to 1)"))
        if post.get("pillar") == "value" and len(tokens(said)) > 15 and mine and np.mean([contrast(a, w)[1] for w in mine]) > 0.5:
            bad.append((f"?dark_slide_{i}", f"picture {i}: a wordy teaching slide in white on dark"))
        if black_screen_text(a, ws):
            bad.append(("black_screen", f"picture {i}: plain words on a black screen"))
    return bad


def grab(path, times, width=720):
    """Frames as arrays, at the given seconds."""
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        def one(i):
            f = os.path.join(tmp, f"{i}.png")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{times[i]:.3f}", "-i", path, "-frames:v", "1", "-vf", f"scale={width}:-2", f], check=True)
            return np.asarray(Image.open(f).convert("RGB")) if os.path.exists(f) else None
        with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as ex:
            out = list(ex.map(one, range(len(times))))
    return [(t, a) for t, a in zip(times, out) if a is not None]

def check_video(path, post, seconds, captions, brand):
    """Words, borders and the opening of a reel. One look every second, five in the first two."""
    times = [0, 0.5, 1.0, 1.5, 1.95] + [float(t) for t in range(3, int(seconds))]
    frames = grab(path, [t for t in times if t < seconds - 0.05])
    with concurrent.futures.ThreadPoolExecutor(os.cpu_count() or 2) as ex:
        seen = list(ex.map(lambda f: read_words(Image.fromarray(f[1]), ("plain", "white")), frames))
    bad, H, W = [], *frames[0][1].shape[:2]
    screen, capt = set(tokens(" ".join(post.get("on_screen") or []))), set(tokens(" ".join(c["text"] for c in captions)))
    listed = screen | capt | set(tokens(" ".join(post.get("in_scene") or [])))
    out, crowded, extra, plain = {}, 0, {}, 0
    for (t, a), ws in zip(frames, seen):
        area = 0
        for w in ws:
            k = norm(w["t"])
            ours = k in screen or k in capt or (len(k) > 4 and difflib.get_close_matches(k, screen | capt, 1, 0.85))
            if ours and len(k) > 2:
                lo, hi = CAPTION_X if k in capt and k not in screen else SAFE_X
                e = 0.007
                if w["x"] / W < lo - e or (w["x"] + w["w"]) / W > hi + e or w["y"] / H < SAFE_Y[0] - e or (w["y"] + w["h"]) / H > SAFE_Y[1] + e:
                    out.setdefault(w["t"], t)
                area += (w["w"] + 12) * w["h"] * 1.5
            elif len(k) > 3 and k.isalpha() and w["conf"] > 85 and not difflib.get_close_matches(k, listed or {""}, 1, 0.75):
                extra.setdefault(k, set()).add(t)
        crowded += area / (W * H) > 0.5
        plain += black_screen_text(a, ws)
    if out:
        w, t = next(iter(out.items()))
        bad.append(("safe_zone", f"text sits where Instagram's buttons go: '{w}' at {t:.0f}s"))
    if crowded > 1:
        bad.append(("?mostly_text", "words fill more than half the screen"))
    if plain >= 0.6 * len(frames):
        bad.append(("black_screen", "plain words on a black screen"))
    often = sorted(k for k, v in extra.items() if len(v) > 1)
    if often:
        bad.append(("?unlisted", f"shows words nobody listed: {', '.join(often[:6])}"))
    early = [norm(w["t"]) for (t, _), ws in zip(frames, seen) if t < 2 for w in ws]
    if any(norm(b) in "".join(early) for b in brand):
        bad.append(("logo_first", "opens on our name or logo"))
    claim = tokens(post.get("claim_on_screen") or (post.get("on_screen") or [""])[0])
    if not claim:
        bad.append(("?claim_by_2s", "no words on screen for someone watching on mute"))
    else:
        share, missing, _ = match(claim, early)
        if share < 0.6:
            bad.append(("?claim_by_2s", f"the main claim can't be read on screen by 2 seconds, missing: {', '.join(missing[:5])}"))
    b = borders([a for _, a in frames[::max(1, len(frames) // 12)]])
    if b:
        bad.append(("borders", f"has bars on the {b[0]}"))
    return bad


def check_ai(folder, post, files):
    """AI label. Anything unsure is held."""
    ai, bad = post.get("ai"), []
    if not isinstance(ai, dict) or not isinstance(ai.get("used_for"), list):
        return [("ai_label", "doesn't say whether AI made any picture, video, voice or person")]
    used = set(ai["used_for"])
    if used - {"image", "video", "voice", "person", "words", "minor edit"}:
        bad.append(("ai_label", f"unknown AI use: {', '.join(sorted(used - {'image', 'video', 'voice', 'person', 'words', 'minor edit'}))}"))
    media = used & {"image", "video", "voice", "person"}
    real = ai.get("realistic")
    if media and real not in (True, False):
        bad.append(("ai_label", "not sure if the AI parts look real, so it's held"))
    if media & {"voice", "person"} and real is False:
        bad.append(("ai_label", "an AI voice or person counts as realistic"))
    if media and real is True and ai.get("label") is not True:
        bad.append(("ai_label", "realistic AI without the AI label"))
    if media and real is False and len(str(ai.get("why_not") or "")) < 20:
        bad.append(("ai_label", "says the AI parts don't look real but not why"))
    for n in files:
        with open(os.path.join(folder, n), "rb") as f:
            blob = f.read()
        if not used and any(m in blob for m in AI_MARKS):
            bad.append(("ai_label", f"{n} carries an AI mark but the post says no AI was used"))
    return bad
