import copy, datetime, json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
V2 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, V2)
os.environ.update(IG_ACCESS_TOKEN="SECRETTOKEN", IG_USER_ID="1", PUBLIC_BASE="https://x.test/main")
os.environ.pop("GITHUB_ACTIONS", None)
os.environ["POSTER_PRIVATE"] = tempfile.mkdtemp()
import copy_rules, cuts, gate, learn, look, meta, publish, results
from PIL import Image, ImageDraw, ImageFont

TODAY = datetime.date(2026, 12, 27)
NOW = datetime.datetime(2026, 12, 27, 17, tzinfo=datetime.timezone.utc)
CFG = {**gate.settings(), "trial_reels_on": True, "page_posts_on": True, "private_loaded": True, "client_words": ["acme dental"], "banned_phrases": ["the big name"]}
TMP = tempfile.mkdtemp()
LINE = "Still waiting for them\nto get back to me"
FACES = dict(hands=True, teeth=True, eyes=True, text=True, shadows=True, motion=True, zoom=200, seconds=25)

def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)

def words_on(im, text, size, xy, fill="white", edge=None):
    ImageDraw.Draw(im).multiline_text(xy, text, font=ImageFont.load_default(size), fill=fill, spacing=size // 4,
                                      stroke_width=6 if edge else 0, stroke_fill=edge)
    return im

def still(name, text, size=96, body="", bg=(244, 240, 232), ink=(25, 25, 25), hw=(1080, 1350), xy=(90, 260), body_size=44, body_ink=None):
    im = words_on(Image.new("RGB", hw, bg), text, size, xy, ink)
    ImageDraw.Draw(im).rectangle((90, 120, 330, 132), fill=(150, 90, 40))
    words_on(im, body, body_size, (90, 760), body_ink or ink).save(os.path.join(TMP, name), quality=93)

def video(name, src="gradients=s=1080x1920:r=30:d=4:speed=0.12:c0=0x355070:c1=0x6d597a:c2=0xb56576:n=3", gain="-10.5dB", text=LINE, xy=(150, 700), size=64, end="afade=t=out:st=3.4:d=0.6", vf="null"):
    im = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
    words_on(im, text, size, xy, "white", "black").save(os.path.join(TMP, "over.png"))
    w, h = (720, 1280) if "720x1280" in src else (1080, 1920)
    ff("-f", "lavfi", "-i", src, "-i", os.path.join(TMP, "over.png"), "-f", "lavfi", "-i", "sine=f=330:r=48000:d=4", "-filter_complex",
       f"[1]scale={w}:{h}[o];[0][o]overlay,{vf}[v];[2]volume=18dB,volume={gain},{end}[a]", "-map", "[v]", "-map", "[a]", "-ar", "48000",
       "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-t", "4", os.path.join(TMP, name))

def remember(fn, seen={}):
    """The same frame is read by many tests, so read it once."""
    def go(im, *a, **k):
        key = (im.size, hash(im.tobytes()), a)
        if key not in seen:
            seen[key] = fn(im, *a, **k)
        return copy.deepcopy(seen[key])
    return go

def setUpModule():
    look.read_words = remember(look.read_words)
    video("good.mp4"); video("loud.mp4", gain="6dB"); video("quiet.mp4", gain="-25dB"); video("small.mp4", src="gradients=s=720x1280:r=30:d=4:speed=0.12")
    video("frozen.mp4", src="color=c=0x336699:s=1080x1920:r=30:d=4"); video("black.mp4", src="color=c=black:s=1080x1920:r=30:d=4")
    video("low.mp4", xy=(150, 1500)); video("deadend.mp4", end="anull"); video("bars.mp4", vf="drawbox=y=0:h=260:c=black:t=fill,drawbox=y=1660:h=260:c=black:t=fill")
    video("logo.mp4", text="Black Arrow\n" + LINE); video("mute.mp4", text="")
    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920", "-frames:v", "1", os.path.join(TMP, "cover.jpg"))
    still("a.jpg", "Our founder\nreads each one"); still("b.jpg", "Where the calls\ngo after five", body="Ring your own office at six tonight.\nCount how long it takes.")
    still("cover6.jpg", "Where law firms\nlose the calls\nthey paid for"); still("dark.jpg", "Plain words", bg=(0, 0, 0), ink=(255, 255, 255))
    still("faint.jpg", "Our founder\nreads each one", ink=(196, 190, 180)); still("tiny.jpg", "Our founder\nreads each one", body="this part is far too small to read", body_size=24)
    still("typo.jpg", "Our foundr\nreads each one")

def tearDownModule():
    shutil.rmtree(TMP)

def review(by, run, mark):
    return {"by": by, "run": run, "fingerprint": mark, "checks": {k: True for k in gate.LOOKS}, "paid_at": 3.2, "ai_check": FACES,
            "saw": "Watched every second frame at full size. Hands, face and words are all clean.",
            "flags_ok": {k: "Looked at it on a phone and it is fine for this one post." for k in ("caption_length", "sentence_average", "slide_words")}}

SAID = {"a.jpg": "Our founder\nreads each one", "b.jpg": "Where the calls\ngo after five\nRing your own office at six tonight.\nCount how long it takes.",
        "cover6.jpg": "Where law firms\nlose the calls\nthey paid for", "dark.jpg": "Plain words", "faint.jpg": "Our founder\nreads each one",
        "tiny.jpg": "Our founder\nreads each one\nthis part is far too small to read", "typo.jpg": "Our founder\nreads each one"}

def sound_mark(path):
    import sound
    return sound.mark(path)

class Base(unittest.TestCase):
    def setUp(self):
        self.q = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.q)

    def make(self, pid="p1", sign=True, approve=True, video="good.mp4", side=None, **over):
        d = os.path.join(self.q, pid); os.makedirs(d)
        p = {"pillar": "top", "stage": "unaware", "format": "trial_reel", "desire": "to be answered", "hook": f"still waiting {pid}",
             "next_step": "follow", "caption": "some people are still on hold.", "on_screen": [LINE], "kind": "talking",
             "sent_by_to": "An office manager sends it to the partner.", "origin": "original", "template": f"layout {pid}", "angle": f"angle {pid}",
             "ai": {"used_for": []}, "forecasts": [{"by": b, "run": b, "score": 55} for b in "abc"],
             "media": ["v.mp4"], "cover": "cover.jpg", "audio": {"source": "epidemic", "track": "Slow Room"}, "bet": "proven",
             "tags": {"hook_style": "quiet joke", "topic": "slow replies", "look": "candlelit"}}
        p.update(over)
        if p["format"] in ("reel", "trial_reel"):
            shutil.copy(os.path.join(TMP, video), os.path.join(d, "v.mp4")); shutil.copy(os.path.join(TMP, "cover.jpg"), d)
            snd = {"video": sound_mark(os.path.join(d, "v.mp4")), "ok": True, "voice": False, "hold": [], "words": [], "text": ""}
            for n, v in {"sound.json": snd, **(side or {})}.items():
                json.dump({**snd, **v} if n == "sound.json" else v, open(os.path.join(d, n), "w"))
        else:
            p["cover"] = None
            p.setdefault("slides", [SAID[n] for n in p["media"]])
            for n in p["media"]:
                shutil.copy(os.path.join(TMP, n), d)
        m = gate.fingerprint(d, p)
        if sign:
            p["reviews"] = [review("maker", "r1", m), review("checker", "r2", m)]
        if approve:
            p["approval"] = {"by": "Rowdy", "fingerprint": m, "where": "chat"}
        json.dump(p, open(os.path.join(d, "post.json"), "w"))
        return d

    def bad(self, d, **k):
        return gate.run(d, k.pop("ledger", {}), {**CFG, **k}, TODAY)[0]

    def has(self, bad, word):
        self.assertTrue(any(word in b for b in bad), f"{word!r} not in {bad}")

class Gate(Base):
    def test_good_trial_reel_passes(self):
        self.assertEqual(self.bad(self.make()), [])

    def test_good_page_post_passes(self):
        d = self.make(pillar="bottom", stage="most", format="image", media=["a.jpg"], caption="Message us. Our founder reads every one.")
        self.assertEqual(self.bad(d), [])

    def test_words_that_must_never_go_out(self):
        page = dict(pillar="bottom", stage="most", format="image", media=["a.jpg"])
        for i, (cap, why) in enumerate([
                ("Four new clients a month.", "promising"), ("We guarantee it.", "promising"), ("We can double your bookings.", "promising"),
                ("You will get booked out.", "promising"), ("20% off this week", "discount"), ("Free trial, no card.", "discount"),
                ("Only two spots left.", "scarcity"), ("Simple \u2014 and quiet.", "dash"), ("A game-changer.", "hype"),
                ("Call 303 555 0123.", "phone number"), ("jane@clinic.com asked us.", "email"), ("How Acme Dental did it.", "names a client"), ("The Big Name way.", "isn't approved"),
                ("Most of them never reply.", "no source"), ("One in four firms never reply.", "no source"), ("It takes 13 minutes.", "no source"),
                ("Hi {{first_name}}", "placeholder"), ("This is insane.", "wince"), ("Look at this \U0001F525", "emoji"), ("Comment GUIDE and it is yours.", "isn't switched on")]):
            with self.subTest(cap):
                self.has(self.bad(self.make(f"w{i}", caption=cap, **page)), why)

    def test_words_on_the_picture_count_too(self):
        self.has(self.bad(self.make(pillar="bottom", stage="most", format="image", media=["a.jpg"], slides=["Four new clients a month."])), "promising")

    def test_figures_pass_only_with_an_opened_source(self):
        page = dict(pillar="middle", stage="problem", format="carousel", media=["cover6.jpg", "b.jpg"], caption="It takes 13 minutes.")
        c = {"text": "13 minutes", "source_url": "https://example.com/study", "source_says": "median reply 13 minutes", "opened_on": "2026-12-20", "period": "calls in 2024"}
        self.assertEqual(self.bad(self.make("c1", claims=[c], **page)), [])
        self.has(self.bad(self.make("c2", claims=[{**c, "opened_on": "2026-08-01"}], **page)), "not opened recently")
        self.has(self.bad(self.make("c3", claims=[{**c, "source_url": ""}], **page)), "no source link")
        self.has(self.bad(self.make("c4", claims=[{**c, "period": ""}], **page)), "time period")

    def test_top_posts_never_name_us_or_pitch_stage(self):
        self.has(self.bad(self.make("t1", caption="Black Arrow answers.")), "can't name us")
        self.has(self.bad(self.make("t2", stage="most")), "does not belong")
        self.has(self.bad(self.make("t3", stage=["unaware", "problem"])), "does not belong")
        self.has(self.bad(self.make("t4", pillar="bottom", stage="most")), "trial reels are for the top")

    def test_value_posts_teach_and_never_pitch(self):
        v = dict(pillar="value", stage="solution", format="carousel", media=["cover6.jpg", "b.jpg"], caption="Save this for later.", teaches=["one", "two", "three"])
        self.assertEqual(self.bad(self.make("k1", **v)), [])
        self.has(self.bad(self.make("k2", **{**v, "teaches": ["one"]})), "teach at least three")
        self.has(self.bad(self.make("k3", **{**v, "caption": "Message us to start."})), "don't pitch")
        self.has(self.bad(self.make("k4", **{**v, "caption": "At Black Arrow we know."})), "can't name us")

    def test_keyword_posts_work_in_every_lane_once_live(self):
        tags = {"hook_style": "a", "topic": "b", "look": "c", "offer": "guide"}
        for i, (pl, st) in enumerate([("top", "unaware"), ("value", "solution"), ("middle", "problem"), ("bottom", "product")]):
            d = self.make(f"g{i}", pillar=pl, stage=st, format="image", media=["a.jpg"], caption="Comment GUIDE and it's yours.", keyword={"word": "GUIDE"}, tags=tags, teaches=[1, 2, 3])
            live = {"GUIDE": {"delivers": "https://example.com/guide", "tested_on": "2026-12-20"}}
            self.assertEqual(self.bad(d, live_keywords=live), []); self.has(self.bad(d), "isn't switched on")
            self.has(self.bad(d, live_keywords={"GUIDE": {**live["GUIDE"], "tested_on": "2026-10-01"}}), "really delivers")

    def test_wild_has_to_be_new_and_everything_is_tagged(self):
        led = {"posts": {"old": {"id": "old", "at": "2026-12-01T00:00:00+00:00", "tags": {"hook_style": "quiet joke", "topic": "slow replies", "look": "candlelit"}}}}
        self.has(self.bad(self.make("x1", bet="wild"), ledger=led), "nothing in it is new")
        self.assertEqual(self.bad(self.make("x2", bet="wild", tags={"hook_style": "quiet joke", "topic": "slow replies", "look": "one long shot"}), ledger=led), [])
        self.has(self.bad(self.make("x3", tags={})), "couldn't learn"); self.has(self.bad(self.make("x4", bet=None)), "not marked")

    def test_unapproved_process_name(self):
        self.has(self.bad(self.make(process="Some New Name")), "process name not approved")

    def test_broken_video(self):
        for i, (v, why) in enumerate([("loud.mp4", "distort"), ("quiet.mp4", "loudness"), ("small.mp4", "needs 1080x1920"), ("frozen.mp4", "freezes"), ("black.mp4", "black frames")]):
            with self.subTest(v):
                self.has(self.bad(self.make(f"v{i}", video=v)), why)

    def test_change_after_review_voids_it(self):
        d = self.make()
        p = gate.load(d); p["caption"] += " x"; json.dump(p, open(os.path.join(d, "post.json"), "w"))
        self.has(self.bad(d), "no maker review of this exact version")
        d = self.make("p2", pillar="bottom", stage="most", format="image", media=["a.jpg"])
        shutil.copy(os.path.join(TMP, "b.jpg"), os.path.join(d, "a.jpg"))
        self.has(self.bad(d), "has not approved this exact version")

    def test_reviews_are_real(self):
        d = self.make(); p = gate.load(d)
        for change, why in [(lambda r: r[1].update(run="r1"), "same run"), (lambda r: r.pop(), "no checker review"),
                            (lambda r: r[1]["checks"].update(hands_and_bodies=False), "hands_and_bodies"), (lambda r: r[1].update(saw="ok"), "actually seen")]:
            q = copy.deepcopy(p); change(q["reviews"]); json.dump(q, open(os.path.join(d, "post.json"), "w"))
            self.has(self.bad(d), why)

    def test_switches_and_approval(self):
        self.has(self.bad(self.make("s1"), trial_reels_on=False), "switched off")
        page = dict(pillar="bottom", stage="most", format="image", media=["a.jpg"])
        self.has(self.bad(self.make("s2", approve=False, **page)), "Rowdy has not approved")
        self.has(self.bad(self.make("s3", **page), page_posts_on=False), "switched off")

    def test_repeats(self):
        d = self.make()
        old = {"id": "old", "at": "2026-12-22T00:00:00+00:00", "hook_key": "still waiting p1", "template": "Layout p1", "angle": "angle p1", "picture": gate.picture_hash(os.path.join(d, "cover.jpg"))}
        b = self.bad(d, ledger={"posts": {"old": old}})
        for w in ("same hook", "same template", "same angle", "looks the same"):
            self.has(b, w)
        b = self.bad(d, ledger={"posts": {"old": {**old, "at": "2026-11-01T00:00:00+00:00"}}})
        self.assertEqual(b, ["looks the same as old"])       # words and layouts can come back, a picture never does

    def test_shipped_settings_are_off(self):
        s = gate.settings(); self.assertFalse(s["trial_reels_on"]); self.assertFalse(s["page_posts_on"])

class Publish(Base):
    def setUp(self):
        super().setUp()
        self.calls, self.fail = [], None
        led = os.path.join(gate.PRIVATE, "ledger.json")
        for n in ("ledger.json", "plan.json"):
            if os.path.exists(os.path.join(gate.PRIVATE, n)):
                os.remove(os.path.join(gate.PRIVATE, n))
        json.dump({"on": "2026-12-26", "ok": True}, open(os.path.join(gate.PRIVATE, "account_check.json"), "w"))
        self.addCleanup(shutil.rmtree, os.path.join(V2, "media"), True)
        def post(path, **p):
            self.calls.append((path, p))
            if self.fail and path.endswith(self.fail[0]):
                raise self.fail[1]
            if path.endswith("media_publish"):
                self.assertEqual(json.load(open(led))["posts"]["p1"]["state"], "started")   # saved before posting
            return {"id": f"id{len(self.calls)}"}
        real = publish.pick
        for t in (mock.patch.object(publish, "LEDGER", led), mock.patch.object(meta, "post", post),
                  mock.patch.object(meta, "get", lambda *a, **k: {"status_code": "FINISHED"}), mock.patch.object(meta, "reachable", lambda u: True),
                  mock.patch.object(gate, "settings", lambda: CFG), mock.patch.object(publish, "pick", lambda l, c, n: real(l, c, n, self.q))):
            t.start(); self.addCleanup(t.stop)

    def test_trial_reel_goes_out_as_a_trial_once(self):
        self.make()
        self.assertEqual(publish.main(NOW), 0)
        self.assertEqual(json.loads(self.calls[0][1]["trial_params"]), {"graduation_strategy": "MANUAL"})
        n = len(self.calls)
        publish.main(NOW + datetime.timedelta(days=2))
        self.assertEqual(len(self.calls), n)

    def test_page_post_is_never_sent_as_trial(self):
        self.make(pillar="bottom", stage="most", format="carousel", media=["cover6.jpg", "b.jpg"], caption="Message us.")
        self.assertEqual(publish.main(NOW), 0)
        self.assertFalse(any("trial_params" in p for _, p in self.calls))
        self.assertEqual(self.calls[2][1]["children"], "id1,id2")

    def test_spam_warning_stops_everything_until_a_person_clears_it(self):
        self.make()
        self.fail = ("media_publish", meta.MetaError(400, json.dumps({"error": {"code": 4, "error_subcode": 2207051, "message": "bad SECRETTOKEN"}})))
        self.assertEqual(publish.main(NOW), 1)
        led = publish.load(); self.assertNotIn("SECRETTOKEN", json.dumps(led)); self.assertTrue(led["stopped_until"])
        self.fail = None; n = len(self.calls)
        self.make("p2", hook="something else entirely")
        with mock.patch.object(gate, "check_repeats", lambda *a, **k: []):
            publish.main(NOW + datetime.timedelta(hours=5)); publish.main(NOW + datetime.timedelta(days=30))
        self.assertEqual(len(self.calls), n)

    def test_crash_while_posting_is_never_retried(self):
        self.make(); self.fail = ("media_publish", TimeoutError("lost connection"))
        publish.main(NOW); self.assertIn("unsure", publish.load()["posts"]["p1"]["state"])
        n = len(self.calls); self.fail = None
        publish.main(NOW + datetime.timedelta(days=1)); self.assertEqual(len(self.calls), n)

    def test_limits(self):
        def e(h, f="trial_reel"):
            return {"id": str(h), "format": f, "state": "posted", "at": (NOW - datetime.timedelta(hours=h)).isoformat()}
        t, pg = {"format": "trial_reel"}, {"format": "image"}
        led = lambda *x: {"posts": {str(i): v for i, v in enumerate(x)}}
        self.assertIn("too soon", publish.room(t, led(e(1)), CFG, NOW))
        self.assertIn("2 of 2", publish.room(t, led(e(4), e(8)), CFG, NOW))
        self.assertIsNone(publish.room(t, led(e(4), e(8), e(24 * 8)), CFG, NOW))
        self.assertIn("3 of 3", publish.room(t, led(e(4), e(8), e(12), e(24 * 20)), CFG, NOW))
        same = {"hook_style": "a", "topic": "b", "look": "c"}
        self.assertIn("too much like", publish.room({**t, "tags": {**same, "look": "z"}}, led({**e(4), "tags": same}), CFG, NOW))
        self.assertIsNone(publish.room({**t, "tags": {**same, "look": "z", "topic": "y"}}, led({**e(4), "tags": same}), CFG, NOW))
        self.assertIn("1 of 1", publish.room(pg, led(e(4, "image")), CFG, NOW))

class Labels(Publish):
    """Runs every Publish test again with an AI label on the post, plus these."""
    def make(self, *a, **k):
        k.setdefault("ai", {"used_for": ["video"], "realistic": True, "label": True})
        return super().make(*a, **k)

    def test_label_is_sent_and_checked(self):
        self.make()
        with mock.patch.object(meta, "get", lambda *a, **k: {"status_code": "FINISHED", "is_ai_generated": True}):
            self.assertEqual(publish.main(NOW), 0)
        self.assertEqual(self.calls[0][1]["is_ai_generated"], "true"); self.assertIsNone(publish.load()["stopped_until"])

    def test_everything_stops_when_the_label_is_missing(self):
        self.make(); publish.main(NOW)
        self.assertIn("AI label", publish.load()["stopped_why"])

    def test_label_goes_on_the_carousel_not_its_pictures(self):
        self.make(pillar="bottom", stage="most", format="carousel", media=["cover6.jpg", "b.jpg"], caption="Message us.")
        publish.main(NOW)
        self.assertEqual([("is_ai_generated" in p) for path, p in self.calls if path.endswith("/media")], [False, False, True])

class Safety(Publish):
    def test_nothing_goes_out_without_a_weekly_account_check(self):
        self.make(); f = os.path.join(gate.PRIVATE, "account_check.json")
        for c in ({"on": "2026-12-15", "ok": True}, {"on": "2026-12-26", "ok": False}, {}):
            json.dump(c, open(f, "w")); publish.main(NOW); self.assertEqual(self.calls, [])
        json.dump({"on": "2026-12-26", "ok": True}, open(f, "w"))
        json.dump({"reach_dropped_on": "2026-12-26"}, open(os.path.join(gate.PRIVATE, "plan.json"), "w"))
        publish.main(NOW); self.assertEqual(self.calls, [])

    def test_nothing_goes_out_without_the_private_folder(self):
        self.make()
        with mock.patch.object(gate, "settings", lambda: {**CFG, "private_loaded": False}):
            self.assertEqual(publish.main(NOW), 0)
        self.assertEqual(self.calls, [])

    def test_public_log_never_says_why(self):
        self.make(caption="How Acme Dental did it.")
        with mock.patch.dict(os.environ, GITHUB_ACTIONS="1"), mock.patch("builtins.print") as out:
            publish.main(NOW)
        self.assertNotIn("acme", str(out.call_args_list).lower())
        self.assertIn("acme", open(os.path.join(gate.PRIVATE, "last_run.txt")).read().lower())

    def test_public_files_hold_no_client_names(self):
        self.assertEqual({"client_words", "approved_client_names", "banned_phrases"} & set(json.load(open(os.path.join(V2, "settings.json")))), set())
        self.assertFalse(os.path.exists(os.path.join(V2, "private", "private.json")) and not os.path.exists(os.path.join(V2, ".gitignore")))

PAGE = dict(pillar="bottom", stage="most", format="image", media=["a.jpg"])

class Copy(Base):
    def rules(self, text, **post):
        return {r.lstrip("?") for r, _ in copy_rules.check({"format": "image", "caption": text, **post}, CFG, text)}

    def test_catches(self):
        for text, rule in [("Follow us to get the checklist.", "no_strings"), ("Like this and we'll send it over.", "no_strings"), ("Tag three friends to win.", "no_strings"),
                           ("Save this. Then message us.", "one_ask"), ("Follow for more, and share this with your partner.", "one_ask"), ("You won't believe what they found.", "clickbait"),
                           ("Hey guys, quick one.", "greeting"), ("Your ROAS is lying.", "plain_words"), ("We fixed the IVR.", "plain_words"), ("It's a seamless handoff.", "filler"),
                           ("It's not a lead problem, it's a phone problem.", "not_x"), ("Our client booked nine more consults.", "hidden_result"),
                           ("Are you still in debt from that ad agency?", "status"), (" ".join(["word"] * 27) + ".", "sentence")]:
            with self.subTest(text):
                self.assertIn(rule, self.rules(text))

    def test_leaves_normal_copy_alone(self):
        for text in ("Missed calls go to the next firm on the list.", "Follow up within five minutes.", "Book rates drop when the phone rings out.",
                     "The front desk saves it for Monday. By Monday they have hired someone else.", "Comments pile up. Texts go unread.",
                     "Comment GUIDE or message us GUIDE and we'll send it over.", "WHERE LAW FIRMS LOSE CALLS", "Most PI firms check voicemail once."):
            with self.subTest(text):
                self.assertEqual(self.rules(text, keyword={"word": "GUIDE"}), set())

    def test_explained_terms_are_fine(self):
        t = "Check your CRM, the list where every lead is kept."
        self.assertIn("plain_words", self.rules(t)); self.assertNotIn("plain_words", self.rules(t, explained={"CRM": "the list where every lead is kept"}))

    def test_what_is_said_counts_too(self):
        d = self.make("s1", side={"sound.json": {"text": "And we guarantee it, just like we did for Acme Dental."}})
        b = self.bad(d); self.has(b, "promising"); self.has(b, "names a client")

    def test_client_results_stay_off(self):
        ok = dict(uses_client_result=True, client_ok={"where": "email"}, client_field="law", caption="Over 90 days they answered more calls. That is not typical.")
        self.has(self.bad(self.make("r1", **PAGE, **ok), client_results_ok=False), "aren't approved")
        b = self.bad(self.make("r2", **PAGE, **ok), client_results_ok=True)
        for w in ("time frame", "what is typical", "state rules"):
            self.has(b, w)

    def test_testimonials(self):
        t = dict(testimonial={"real": True, "ok_where": "email", "tie": "paid partner"}, client_field="other", **PAGE)
        self.has(self.bad(self.make("t1", **t)), "tie to us")

class AI(Base):
    def test_label_rules(self):
        for i, (ai, why) in enumerate([(None, "doesn't say whether AI"), ({"used_for": ["video"]}, "not sure"), ({"used_for": ["image"], "realistic": "unsure"}, "not sure"),
                                       ({"used_for": ["video"], "realistic": True}, "without the AI label"), ({"used_for": ["voice"], "realistic": False, "why_not": "x" * 30}, "counts as realistic"),
                                       ({"used_for": ["image"], "realistic": False}, "but not why")]):
            with self.subTest(ai):
                self.has(self.bad(self.make(f"a{i}", ai=ai)), why)
        self.assertEqual(self.bad(self.make("ok", ai={"used_for": ["video"], "realistic": True, "label": True})), [])
        self.assertEqual(self.bad(self.make("ok2", ai={"used_for": ["image"], "realistic": False, "why_not": "Flat paper cut drawing, nobody would think it is real"})), [])

    def test_hidden_ai_mark_in_the_file(self):
        d = self.make("m", **PAGE)
        with open(os.path.join(d, "a.jpg"), "ab") as f:
            f.write(b"trainedAlgorithmicMedia")
        self.has(self.bad(d), "carries an AI mark")

    def test_close_look_is_required(self):
        d = self.make("c", ai={"used_for": ["video"], "realistic": True, "label": True}); p = gate.load(d)
        p["reviews"][1]["ai_check"] = {**FACES, "seconds": 5}; json.dump(p, open(os.path.join(d, "post.json"), "w"))
        self.has(self.bad(d), "close look")

    def test_jokes_and_payoff(self):
        d = self.make("j", humor=True); self.has(self.bad(d), "clear the joke")
        p = gate.load(d); p["reviews"][1].pop("paid_at"); json.dump(p, open(os.path.join(d, "post.json"), "w")); self.has(self.bad(d), "promise is paid")

class Look(Base):
    def test_stills(self):
        for i, (n, why) in enumerate([("dark.jpg", "black screen"), ("faint.jpg", "too faint"), ("tiny.jpg", "40 is the least"), ("typo.jpg", "foundr")]):
            with self.subTest(n):
                self.has(self.bad(self.make(f"l{i}", **{**PAGE, "media": [n]})), why)
        self.has(self.bad(self.make("l9", **PAGE, slides=["Our founder\nreads every single message personally"])), "can't read these")

    def test_reels(self):
        for i, (v, why) in enumerate([("low.mp4", "buttons go"), ("deadend.mp4", "stops dead"), ("bars.mp4", "has bars"), ("logo.mp4", "opens on our name"), ("mute.mp4", "can't be read on screen")]):
            with self.subTest(v):
                self.has(self.bad(self.make(f"r{i}", video=v)), why)

    def test_a_flag_needs_a_written_reason(self):
        d = self.make("f", video="mute.mp4"); p = gate.load(d)
        self.has(self.bad(d), "[flag claim_by_2s")
        p["reviews"][1]["flags_ok"]["claim_by_2s"] = "ok"; json.dump(p, open(os.path.join(d, "post.json"), "w")); self.has(self.bad(d), "[flag claim_by_2s")
        p["reviews"][1]["flags_ok"]["claim_by_2s"] = "The picture alone makes the point, no words needed."; json.dump(p, open(os.path.join(d, "post.json"), "w"))
        self.assertEqual(self.bad(d), [])

def talk(text, start=0.1, rate=0.32, gaps={}):
    out, t = [], start
    for i, w in enumerate(text.split()):
        t += gaps.get(i, 0); out.append({"w": w, "s": round(t, 3), "e": round(t + rate - 0.04, 3)}); t += rate
    return out

class Cuts(unittest.TestCase):
    T = "Half of the calls to law firms never get a call back so thirty people a month hire someone else"
    def lines(self, ws, n=5, **k):
        out = []
        for i in range(0, len(ws), n):
            g = ws[i:i + n]; nxt = ws[i + n]["s"] if i + n < len(ws) else g[-1]["e"] + 0.3
            out.append({"start": g[0]["s"], "end": nxt, "text": " ".join(w["w"] for w in g[:3]) + "\n" + " ".join(w["w"] for w in g[3:])})
        return out
    def found(self, lines, ws, kind="talking", **post):
        return " | ".join(f"{r} {m}" for r, m in cuts.check_captions({"kind": kind, **post}, lines, ws, 30, [], CFG["known_terms"]))

    def test_good_captions_pass(self):
        ws = talk(self.T); self.assertEqual(self.found(self.lines(ws), ws), "")

    def test_bad_captions(self):
        ws, L = talk(self.T), self.lines(talk(self.T))
        self.assertIn("no captions", self.found([], ws))
        self.assertIn("late", self.found([{**L[0], "start": L[0]["start"] + 0.2}] + L[1:], ws)); self.assertIn("early", self.found(L[:1] + [{**L[1], "start": L[1]["start"] - 0.2}] + L[2:], ws))
        self.assertIn("needs 0.83", self.found([{**L[0], "end": L[0]["start"] + 0.6}] + L[1:], ws))
        self.assertIn("too fast", self.found([{**L[0], "end": L[0]["start"] + 0.84}] + L[1:], ws))
        self.assertIn("too long", self.found([{**L[0], "text": "Half of the calls to law firms"}] + L[1:], ws))
        swap = lambda a, b: [{**c, "text": c["text"].replace(a, b)} for c in L]
        self.assertIn("numbers", self.found(swap("thirty", "13"), ws)); self.assertNotIn("numbers", self.found(swap("thirty", "30"), ws))
        self.assertIn("don't match what is said", self.found(swap("law firms", "tax people"), ws)); self.assertIn("flips the meaning", self.found(swap("never", "ever"), ws)); self.assertIn("nobody checked", self.found(swap("firms", "Harlow"), ws))
        self.assertIn("written wrong", self.found(swap("law", "acme"), ws, names=["Acme"]))

    def test_pace(self):
        f = lambda kind, sec, ch, ws=(): " | ".join(m for _, m in cuts.check_pace({"kind": kind}, sec, ch, list(ws)))
        self.assertEqual(f("talking", 16, [4, 8, 12]), ""); self.assertIn("new shot every", f("talking", 16, [1, 2, 3, 4, 5, 6, 7, 8])); self.assertIn("one shot runs", f("talking", 16, [1, 2, 3.5]))
        self.assertEqual(f("montage", 6, [1.2, 2.4, 3.6, 4.8]), ""); self.assertIn("a shot of only", f("skit", 9, [3, 3.3, 6])); self.assertIn("what kind", f("vlog", 9, []))
        self.assertIn("silence", f("talking", 8, [4], talk(self.T, gaps={5: 0.9}))); self.assertNotIn("silence", f("talking", 8, [4], talk(self.T, gaps={5: 0.6, 9: 0.7})))
        self.assertIn("silence", f("talking", 8, [4], talk(self.T, gaps={5: 0.6, 9: 0.7, 12: 0.6}))); self.assertIn("words a minute", f("talking", 8, [4], talk(self.T + " " + self.T, rate=0.2)))

    def test_clicks_and_endings(self):
        import numpy as np
        t = np.arange(cuts.SR * 3) / cuts.SR; rng = np.random.default_rng(1)
        x = (0.2 * np.sin(2 * np.pi * 180 * t) * (1 + 0.5 * np.sin(2 * np.pi * 3 * t)) + rng.normal(0, 0.004, len(t))).astype(np.float32)
        self.assertEqual(cuts.clicks(x), []); y = x.copy(); y[72000:] += 0.3; self.assertTrue(any(abs(c - 1.5) < 0.01 for c in cuts.clicks(y, [1.5])))
        self.assertTrue(cuts.stops_dead(x)); self.assertFalse(cuts.stops_dead(x * np.clip((3 - t) / 0.5, 0, 1).astype(np.float32)))

    def test_sound_check_belongs_to_this_video(self):
        import numpy as np
        quiet = np.zeros(cuts.SR * 2, np.float32); ws = talk(self.T)
        ask = lambda s, **p: " | ".join(m for _, m in cuts.check_sound({"audio": {"source": "epidemic", "track": "x"}, "hook": "half the calls never get a call back", **p}, "abc", s, quiet, []))
        ok = {"video": "abc", "ok": True, "voice": True, "words": ws, "mix": {"gap": 16}}
        self.assertEqual(ask(ok, hook="half of the calls to law firms"), ""); self.assertIn("nobody has listened", ask({})); self.assertIn("different version", ask({**ok, "video": "zzz"}))
        self.assertIn("10 is the least", ask({**ok, "mix": {"gap": 7}})); self.assertIn("15 is better", ask({**ok, "mix": {"gap": 12}})); self.assertIn("nobody measured", ask({**ok, "mix": None}))
        self.assertIn("says hold", ask({**ok, "ok": False})); self.assertIn("greeting", ask({**ok, "words": talk("Hey guys so today " + self.T)})); self.assertIn("first 3 seconds", ask({**ok, "words": talk("So I was sitting here the other day and " + self.T)}))

L = gate.settings()["learning"]

class Learn(unittest.TestCase):
    def posts(self, n, lift=2.5, days=1.5, **over):
        """Posts where the candlelit look gets lift times the sends."""
        import random
        r, ps, rs = random.Random(4), [], {}
        for i in range(n):
            look_, reach = ["candlelit", "daylight", "desk"][i % 3], r.randint(250, 600)
            ps.append({"id": str(i), "pillar": "top", "format": "trial_reel", "seconds": 20, "at": (NOW - datetime.timedelta(days=(n - i) * days + 4)).isoformat(),
                       "tags": {"look": look_, "topic": f"t{r.randint(0, 3)}", "hook_style": f"h{r.randint(0, 3)}"}, **over})
            rs[str(i)] = {"day3": {"reach": reach, "shares": round(reach * 0.01 * (lift if look_ == "candlelit" else 1) * r.uniform(0.7, 1.3)), "likes": reach // 20}}
        return ps, rs

    def grow(self, ps, rs):
        """Judges once per new post, like the daily run does."""
        mem = {}
        for i in range(8, len(ps) + 1):
            mem = learn.judge(ps[:i], rs, mem, learn.when(ps[i - 1]) + datetime.timedelta(days=4), L)[0]
        return mem

    def test_a_real_winner_is_found_but_not_early(self):
        ps, rs = self.posts(90)
        self.assertEqual(self.grow(ps[:42], rs)["look: candlelit"]["status"], "testing")        # 14 posts of it, too few
        self.assertIn(self.grow(ps[:60], rs)["look: candlelit"]["status"], ("confirming", "winner")); self.assertEqual(self.grow(ps, rs)["look: candlelit"]["status"], "winner")

    def test_no_winner_from_a_fast_burst(self):
        ps, rs = self.posts(75, days=0.2); self.assertNotIn("winner", {v["status"] for v in self.grow(ps, rs).values()})

    def test_one_lucky_post_is_not_a_winner(self):
        ps, rs = self.posts(60, lift=1); rs["20"]["day3"]["shares"] = 5000
        now = NOW; rows = learn.effects(ps, rs, L); lucky = [r for r in rows if r["p"]["tags"]["topic"] == ps[20]["tags"]["topic"]]
        w = learn.weigh(lucky, now, L); self.assertLessEqual(max(w) / sum(w), 0.2501)
        self.assertNotIn("winner", {v["status"] for v in self.grow(ps, rs).values()})

    def test_a_winner_that_hurts_something_else_is_blocked(self):
        ps, rs = self.posts(90)
        for p in ps:
            rs[p["id"]]["day3"]["reels_skip_rate"] = 80 if p["tags"]["look"] == "candlelit" else 40
        self.assertEqual(self.grow(ps, rs)["look: candlelit"]["status"], "testing")

    def test_young_posts_do_not_count(self):
        ps, rs = self.posts(30); self.assertEqual(learn.effects(ps, {k: {"day1": v["day3"], "latest": v["day3"]} for k, v in rs.items()}, L), [])

    def test_trial_and_page_are_never_mixed(self):
        a, ra = self.posts(20); b, rb = self.posts(20, format="image", pillar="bottom", seconds=0)
        for p in b: p["id"] = "b" + p["id"]
        rb = {"b" + k: {"day3": {**v["day3"], "shares": v["day3"]["shares"] * 9}} for k, v in rb.items()}
        rows = learn.effects(a + b, {**ra, **rb}, L)
        for who in ("trial", "page"):
            self.assertLess(abs(sum(r["e"] for r in rows if learn.audience(r["p"]) == who)) / 20, 0.15)

    def test_losers_rest(self):
        ps, rs = self.posts(60, lift=0.2); self.assertEqual(self.grow(ps, rs)["look: candlelit"]["status"], "retired")

    def test_slots(self):
        for n in (0, 4, 30, 60):
            ps, rs = self.posts(n)
            seen = [s for k in range(20) for s in learn.plan(ps + [dict(ps[0], id=f"x{j}") for j in range(k)] if ps else [], rs, 20, k, now=NOW, L=L, ideas=["one", "two"])["next"][:20]]
            c = {b: sum(s["bet"] == b for s in seen) / len(seen) for b in L["slots_of_20"]}
            self.assertAlmostEqual(c["proven"], 0.65, delta=0.08); self.assertAlmostEqual(c["remix"], 0.2, delta=0.08); self.assertAlmostEqual(c["wild"], 0.1, delta=0.05); self.assertGreater(c["holdout"], 0)
            self.assertTrue(all(s["keep"].get("format") == "trial_reel" and s["pillar"] == "top" for s in seen if s["bet"] == "wild"))
            self.assertGreaterEqual(len({s["pillar"] for s in seen}), 5)
        p = learn.plan(*self.posts(60), 40, 1, now=NOW, L=L); looks = [s["keep"].get("look") for s in p["next"] if s["bet"] == "proven"]
        self.assertGreater(looks.count("candlelit"), len(looks) / 2)

    def test_rests_and_reviews(self):
        ps, rs = self.posts(3); ps[2].update(at=(NOW - datetime.timedelta(days=5)).isoformat(), hook_key="still waiting", template="big quote", angle="after five")
        self.assertEqual(learn.resting(ps, NOW, L), {"hook": ["still waiting"], "template": ["big quote"], "angle": ["after five"]})
        self.assertEqual(learn.resting(ps, NOW + datetime.timedelta(days=4), L)["template"], [])

    def test_bad_guessers_are_dropped(self):
        ps, rs = self.posts(60); rows = learn.effects(ps, rs, L)
        for r in rows:
            r["p"]["forecasts"] = [{"by": "good", "score": 50 + 10 * r["e"]}, {"by": "backwards", "score": 50 - 10 * r["e"]}]
        j = learn.scorers(rows, L); self.assertTrue(j["good"]["use"]); self.assertFalse(j["backwards"]["use"])
        self.assertEqual(learn.forecast({"forecasts": [{"by": "good", "score": 90}, {"by": "backwards", "score": 10}]}, j), 70)

    def test_reach_drop_raises_the_alarm(self):
        ps, _ = self.posts(12); rs = {p["id"]: {"day1": {"reach": 400 if i < 9 else 20}} for i, p in enumerate(ps)}
        p = learn.plan(ps, rs, now=NOW, L=L); self.assertTrue(p["reach_dropped_on"]); self.assertIn("Account Status", p["alerts"][0])

    def test_snapshots_are_taken_once_and_on_time(self):
        n = lambda r: {"reach": r}
        row = results.snapshot({}, 30, n(5), CFG); row = results.snapshot(row, 75, n(9), CFG); row = results.snapshot(row, 90, n(99), CFG)
        self.assertEqual((row["day1"], row["day3"]), (n(5), n(9))); self.assertNotIn("day3", results.snapshot({}, 130, n(9), CFG))

if __name__ == "__main__":
    unittest.main()
