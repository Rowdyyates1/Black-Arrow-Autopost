"""Pacing, captions and sound of a finished reel.

The heavy listening is done once, where the reel is made, by sound.py. It writes sound.json, which
carries the video file's own fingerprint. If the video changes by one byte, that file stops counting.
"""
import re, subprocess
import numpy as np
from copy_rules import GREETING

# seconds per shot (from, to), longest silence, short pauses allowed on purpose, how long those may be
PACE = {"talking": (3, 5, 0.5, 2, 0.8), "teaching": (3, 6, 0.6, 0, 0.6), "skit": (2, 4, 1.2, 0, 1.2),
        "brand_film": (2.5, 5, None, 0, None), "montage": (0.8, 2, None, 0, None)}
SR = 48000
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
FRAME_SLACK = 2


def shot_changes(path, planned=()):
    """Cuts the picture shows, plus the ones the maker listed (a jump cut on one face is easy to miss)."""
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vf", "scale=270:-2,select='gt(scene,0.28)',showinfo", "-an", "-f", "null", "-"],
                       capture_output=True, text=True)
    got = [float(x) for x in re.findall(r"pts_time:([\d.]+)", p.stderr)]
    out = []
    for t in sorted(got + [float(x) for x in planned]):
        if t > 0.1 and (not out or t - out[-1] > 0.12):
            out.append(t)
    return out

def samples(path):
    p = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-map", "0:a:0", "-ac", "1", "-ar", str(SR), "-f", "f32le", "-"], capture_output=True)
    return np.frombuffer(p.stdout, np.float32)

def clicks(x, near=None):
    """Seconds where the sound jumps for a moment, like a bad edit. near: only look around these times."""
    if len(x) < SR // 2:
        return []
    d = np.abs(np.diff(x, 2))
    win = SR // 1000                                      # 1 ms blocks
    n = len(d) // win
    peak = d[:n * win].reshape(n, win).max(axis=1)
    out = []
    for i in range(12, n - 12):
        around = np.r_[peak[i - 12:i - 2], peak[i + 3:i + 13]]
        if peak[i] > 0.02 and peak[i] > 9 * (np.median(around) + 1e-4) and peak[i] > 4 * around.max():
            t = i * win / SR
            if (near is None or any(abs(t - c) < 0.06 for c in near)) and (not out or t - out[-1] > 0.05):
                out.append(round(t, 3))
    return out

def stops_dead(x):
    """True when the sound is still going strong at the very last moment."""
    if len(x) < SR:
        return False
    db = lambda y: 20 * np.log10(float(np.sqrt(np.mean(y ** 2))) + 1e-7)
    end = len(x) - int(np.argmax(np.abs(x[::-1]) > 1e-4))   # the file may have a few empty samples at the end
    y = x[:end] if len(x) - end < SR // 20 else x
    return db(y[-SR // 40:]) > -38 and db(y[-SR // 40:]) > db(y[-SR:]) - 9

def _num(w):
    w = re.sub(r"[^a-z0-9.%$]", "", w.lower()).strip(".")
    if w in ONES:
        return str(ONES.index(w))
    if w in TENS:
        return str(TENS[w])
    return w

def said(text):
    """Words in a form where '30' and 'thirty' and 'twenty-five' and '25' match."""
    out, raw = [], [_num(w) for w in re.split(r"[\s\u2014-]+", text or "")]
    for w in [r for r in raw if r]:
        if out and out[-1].isdigit() and w.isdigit() and int(out[-1]) in TENS.values() and 0 < int(w) < 10 and out[-1] != w:
            out[-1] = str(int(out[-1]) + int(w))
        elif w in ("percent", "dollars") and out:
            out[-1] = ("$" + out[-1]) if w == "dollars" else out[-1] + "%"
        else:
            out.append(w)
    return out


def check_pace(post, seconds, changes, words):
    kind = post.get("kind")
    if kind not in PACE:
        return [("kind", f"doesn't say what kind of reel it is: {', '.join(PACE)}")]
    lo, hi, dead, extra, longest = PACE[kind]
    bad, edges = [], [0.0] + list(changes) + [seconds]
    shots = [b - a for a, b in zip(edges, edges[1:])]
    mean = seconds / len(shots)
    if not lo <= mean <= hi + 0.05:
        bad.append(("?pace", f"a new shot every {mean:.1f}s, {kind.replace('_', ' ')} usually runs {lo} to {hi}s"))
    if max(shots) > 2 * hi:
        bad.append(("?long_shot", f"one shot runs {max(shots):.1f}s"))
    if kind != "montage" and min(shots[:-1] or [9]) < 0.5:
        bad.append(("?short_shot", f"a shot of only {min(shots[:-1]):.2f}s"))
    if words:
        gaps = sorted((round(b["s"] - a["e"], 2), round(a["e"], 1)) for a, b in zip(words, words[1:]))
        if dead is not None:
            long = [g for g in gaps if g[0] > dead + 0.01]
            if len(long) > extra or any(g[0] > longest + 0.01 for g in long):
                bad.append(("?dead_air", f"{long[-1][0]}s of silence at {long[-1][1]}s"))
        talk = words[-1]["e"] - words[0]["s"]
        rate = len(words) / max(0.5, talk) * 60
        if talk > 4 and not 130 <= rate <= 220:
            bad.append(("?speech_pace", f"speaks at {rate:.0f} words a minute, 130 to 220 is normal"))
    return bad

def check_captions(post, lines, words, fps, changes, known):
    if words and not lines:
        return [("captions", "somebody talks but there are no captions")]
    bad = []
    top = 18 if post.get("kind") == "teaching" else 20
    for a, b in zip(lines, lines[1:]):
        if b["start"] < a["end"] - 0.02:
            bad.append(("captions", f"two captions overlap at {b['start']:.1f}s")); break
    for c in lines:
        rows, dur = c["text"].split("\n"), c["end"] - c["start"]
        rate = len(c["text"].replace("\n", " ")) / max(0.05, dur)
        at = f"at {c['start']:.1f}s"
        if rate > 20.05:
            bad.append(("captions", f"caption goes by too fast {at}: {rate:.0f} characters a second, 20 is the most"))
        elif rate > top + 0.05:
            bad.append(("?caption_speed", f"caption is quick for teaching {at}: {rate:.0f} characters a second"))
        if len(rows) > 3 or max(map(len, rows)) > 25:
            bad.append(("captions", f"caption is too long {at}: 25 characters a line, 3 lines at the very most"))
        elif len(rows) == 3:
            bad.append(("?caption_lines", f"caption has 3 lines {at}, 2 is better"))
        if not 0.83 <= dur + 0.005 or dur > 7:
            bad.append(("captions", f"caption is up for {dur:.2f}s {at}, needs 0.83 to 7"))
    if words and lines:
        slack = FRAME_SLACK / max(1.0, fps) + 0.005
        for c in lines:
            first = said(c["text"])[:1]
            near = [w["s"] for w in words if said(w["w"])[:1] == first and abs(w["s"] - c["start"]) < 1.2]
            if not near:
                continue                                  # wording is checked below
            off = min((c["start"] - s for s in near), key=abs)
            at_cut = any(abs(c["start"] - t) < 1.5 / max(1.0, fps) for t in [0.0] + list(changes))
            if off > slack or (off < -slack and not at_cut):
                bad.append(("captions", f"caption at {c['start']:.1f}s is {abs(off) * 1000:.0f} ms {'late' if off > 0 else 'early'}")); break
        cap, spoke = said(" ".join(c["text"] for c in lines)), said(" ".join(w["w"] for w in words))
        nums = lambda ws: sorted(w for w in ws if re.search(r"\d", w))
        if nums(cap) != nums(spoke):
            bad.append(("captions", f"numbers in the captions don't match what is said: {nums(cap)} and {nums(spoke)}"))
        no = lambda ws: sorted(w for w in ws if w in ("not", "no", "never", "none", "without") or w.endswith("nt") and w[:-2] in ("do", "does", "did", "is", "are", "was", "were", "ca", "wo", "could", "would", "should", "has", "have", "had"))
        if no(cap) != no(spoke):
            bad.append(("captions", "a 'not' or 'never' is missing or added in the captions, which flips the meaning"))
        a, b = set(cap), set(spoke)
        off = (len(a - b) + len(b - a)) / max(1, len(a | b))
        if off > 0.12:
            bad.append(("captions", f"captions don't match what is said: {', '.join(sorted((a - b) | (b - a))[:6])}"))
    names = post.get("names") or []
    text = " ".join(c["text"] for c in lines)
    for n in names:
        if n.lower() in text.lower() and n not in text:
            bad.append(("captions", f"a name is written wrong in the captions: should be '{n}'"))
    listed = {x for n in names for x in n.split()} | set(known) | {"I"}
    odd = {w.strip(".,?!'\u2019\"").removesuffix("'s").removesuffix("\u2019s") for c in lines for w in c["text"].replace("\n", " ").split()[1:] if re.match(r"[A-Z][a-z]+", w)}
    starts = {w for w in odd if re.search(rf"[.?!]\s+{re.escape(w)}\b", " ".join(c["text"] for c in lines))}
    odd = sorted(w for w in odd - starts if w not in listed and not w.startswith("I'"))
    if odd:
        bad.append(("?names", f"a name that nobody checked: {', '.join(odd[:5])}"))
    return bad

def check_sound(post, video_mark, snd, x, changes):
    """snd is sound.json. x is the sound of the finished file."""
    bad, audio = [], post.get("audio") or {}
    if stops_dead(x):
        bad.append(("sound_end", "the sound stops dead at the end, it needs a short fade"))
    c = clicks(x, changes)
    if c:
        bad.append(("click", f"a click at the cut at {c[0]:.1f}s"))
    else:
        c = clicks(x)
        if len(c) > 1:
            bad.append(("?click", f"possible clicks at {', '.join(f'{t:.1f}s' for t in c[:4])}"))
    if not snd:
        return bad + [("sound_check", "nobody has listened to it yet. Run sound.py on the finished file")]
    if snd.get("video") != video_mark:
        return bad + [("sound_check", "the sound check was done on a different version of the video")]
    if not snd.get("ok"):
        bad.append(("sound_check", "the sound check says hold: " + "; ".join(snd.get("hold") or ["no reason given"])))
    if audio.get("source") == "epidemic" and not audio.get("track"):
        bad.append(("music", "no track name on file for the music"))
    if snd.get("voice") and audio.get("music", audio.get("source") == "epidemic"):
        gap = (snd.get("mix") or {}).get("gap")
        if gap is None:
            bad.append(("voice_over_music", "nobody measured the voice against the music"))
        elif gap < 10:
            bad.append(("voice_over_music", f"voice is only {gap:.1f} LU above the music, 10 is the least"))
        elif gap < 15:
            bad.append(("?voice_over_music", f"voice is {gap:.1f} LU above the music, 15 is better"))
    if snd.get("voice"):
        ws = snd.get("words") or []
        first = " ".join(w["w"] for w in ws[:6])
        if re.search(GREETING, first, re.I):
            bad.append(("greeting", f"the first thing said is a greeting: '{first}'"))
        hook, early = [w for w in said(post.get("spoken_claim") or post.get("hook")) if len(w) > 3], set(said(" ".join(w["w"] for w in ws if w["e"] <= 3.2)))
        if hook and sum(w in early for w in hook) / len(hook) < 0.6:
            bad.append(("?claim_by_3s", "the main claim isn't said in the first 3 seconds"))
    return bad
