#!/usr/bin/env python3
"""Listens to a finished reel and writes sound.json beside it. Run it where the reel is made, last.

    python v2/sound.py REEL.mp4                                          music or graphics only
    python v2/sound.py REEL.mp4 --voice voice.wav --music music.wav      somebody talks over music
    python v2/sound.py REEL.mp4 --voice voice.wav                        somebody talks, no music

voice.wav and music.wav are the two layers exactly as they were mixed. Uses the clean-cuts skill for the
listening: set CLEAN_CUTS to its folder. Exit code 1 means hold.
"""
import argparse, hashlib, json, os, re, subprocess, sys, tempfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cuts


def mark(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()

def loud(path, when=None):
    """Loudness in LUFS. when: only these (from, to) seconds."""
    f = "ebur128"
    if when:
        f = "aselect='" + "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in when) + "',asetpts=N/SR/TB," + f
    p = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-vn", "-af", f, "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"I:\s+(-?[\d.]+) LUFS", p.stderr[p.stderr.rfind("Summary:"):])
    return float(m.group(1)) if m else -70.0

def same_sound(full, parts):
    """How well the layers add up to the finished sound, 0 to 1. Catches layers from another version."""
    n = min(map(len, [full, *parts]))
    A = np.stack([p[:n] for p in parts], 1).astype(np.float64); y = full[:n].astype(np.float64)
    k, *_ = np.linalg.lstsq(A, y, rcond=None)
    fit = A @ k
    return float(np.corrcoef(fit, y)[0, 1]), k

def stretches(words, gap=0.35):
    out = []
    for w in words:
        if out and w["s"] - out[-1][1] < gap:
            out[-1][1] = w["e"]
        else:
            out.append([w["s"], w["e"]])
    return out

def listen(video, voice):
    d = os.environ.get("CLEAN_CUTS")
    if not d or not os.path.exists(os.path.join(d, "scripts", "cc.sh")):
        sys.exit("Set CLEAN_CUTS to the clean-cuts skill folder first.")
    with tempfile.TemporaryDirectory() as w:
        p = subprocess.run(["bash", os.path.join(d, "scripts", "cc.sh"), "audit", video, w] + ([] if voice else ["--no-voice"]), capture_output=True, text=True)
        f = os.path.join(w, "audit.json")
        if not os.path.exists(f):
            sys.exit("clean-cuts could not check it: " + (p.stderr or p.stdout)[-400:])
        rep, ws = json.load(open(f)), []
        if voice and os.path.exists(os.path.join(w, "words.json")):
            ws = [dict(w=x["w"], s=round(x["s"], 3), e=round(x["e"], 3)) for x in json.load(open(os.path.join(w, "words.json")))["words"]]
    return rep, ws

def measure(video, voice=None, music=None):
    rep, ws = listen(video, bool(voice))
    out = dict(video=mark(video), voice=bool(voice), seconds=rep.get("seconds"), lufs=rep.get("lufs"), peak=rep.get("peak"),
               hold=list(rep.get("hold") or []), note=list(rep.get("note") or []), words=ws, text=rep.get("text", ""))
    if voice and music:
        fit, k = same_sound(cuts.samples(video), [cuts.samples(voice), cuts.samples(music)])
        if fit < 0.95 or min(k) <= 0:
            out["hold"].append(f"the voice and music layers don't add up to this video (match {fit:.2f})")
        talk = stretches(ws)
        gain = 20 * np.log10(max(k[0], 1e-6) / max(k[1], 1e-6))
        out["mix"] = dict(gap=round(loud(voice, talk) - loud(music, talk) + gain, 1), match=round(fit, 3))
    out["ok"] = not out["hold"]
    return out

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("video"); ap.add_argument("--voice"); ap.add_argument("--music"); ap.add_argument("--out"); a = ap.parse_args()
    r = measure(a.video, a.voice, a.music)
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.video)), "sound.json")
    json.dump(r, open(out, "w"), indent=1)
    print(("OK    " if r["ok"] else "HOLD  ") + out); [print("  -", h) for h in r["hold"]]; [print("  note:", n) for n in r["note"]]
    if r.get("mix"):
        print(f"  voice is {r['mix']['gap']} LU above the music")
    sys.exit(0 if r["ok"] else 1)
