import copy, datetime, json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock
V2 = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, V2)
os.environ.update(IG_ACCESS_TOKEN="SECRETTOKEN", IG_USER_ID="1", PUBLIC_BASE="https://x.test/main")
os.environ.pop("GITHUB_ACTIONS", None)
import gate, learn, meta, publish

TODAY = datetime.date(2026, 12, 27)
NOW = datetime.datetime(2026, 12, 27, 17, tzinfo=datetime.timezone.utc)
CFG = {**gate.settings(), "trial_reels_on": True, "page_posts_on": True}
TMP = tempfile.mkdtemp()

def ff(*a):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *a], check=True)

def video(name, src="testsrc2=s=1080x1920:r=30:d=4", gain="-10.5dB", extra=()):
    ff("-f", "lavfi", "-i", src, "-f", "lavfi", "-i", "sine=f=330:r=48000:d=4", "-af", f"volume=18dB,volume={gain}",
       "-ar", "48000", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", *extra, "-shortest", os.path.join(TMP, name))

def setUpModule():
    video("good.mp4"); video("loud.mp4", gain="6dB"); video("quiet.mp4", gain="-25dB"); video("small.mp4", src="testsrc2=s=720x1280:r=30:d=4")
    video("frozen.mp4", src="color=c=0x336699:s=1080x1920:r=30:d=4"); video("black.mp4", src="color=c=black:s=1080x1920:r=30:d=4")
    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1920", "-frames:v", "1", os.path.join(TMP, "cover.jpg"))
    ff("-f", "lavfi", "-i", "testsrc2=s=1080x1350", "-frames:v", "1", os.path.join(TMP, "a.jpg"))
    ff("-f", "lavfi", "-i", "smptebars=s=1080x1350", "-frames:v", "1", os.path.join(TMP, "b.jpg"))

def tearDownModule():
    shutil.rmtree(TMP)

def review(by, run, mark):
    return {"by": by, "run": run, "fingerprint": mark, "checks": {k: True for k in gate.LOOKS},
            "saw": "Watched every second frame at full size. Hands, face and words are all clean."}

class Base(unittest.TestCase):
    def setUp(self):
        self.q = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.q)

    def make(self, pid="p1", sign=True, approve=True, video="good.mp4", **over):
        d = os.path.join(self.q, pid); os.makedirs(d)
        p = {"pillar": "top", "stage": "unaware", "format": "trial_reel", "desire": "to be answered", "hook": f"still waiting {pid}",
             "next_step": "follow", "caption": "some people are still on hold.", "on_screen": ["still waiting for them to get back to me"],
             "media": ["v.mp4"], "cover": "cover.jpg", "audio": {"source": "epidemic"}, "bet": "proven",
             "tags": {"hook_style": "quiet joke", "topic": "slow replies", "look": "candlelit"}}
        p.update(over)
        if p["format"] in ("reel", "trial_reel"):
            shutil.copy(os.path.join(TMP, video), os.path.join(d, "v.mp4")); shutil.copy(os.path.join(TMP, "cover.jpg"), d)
        else:
            p["cover"] = None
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
                ("Call 303 555 0123.", "phone number"), ("jane@clinic.com asked us.", "email"), ("How Paragon did it.", "names a client"),
                ("Most of them never reply.", "no source"), ("One in four firms never reply.", "no source"), ("It takes 13 minutes.", "no source"),
                ("Hi {{first_name}}", "placeholder"), ("This is insane.", "wince"), ("Look at this \U0001F525", "emoji"), ("Comment GUIDE and it is yours.", "isn't switched on")]):
            with self.subTest(cap):
                self.has(self.bad(self.make(f"w{i}", caption=cap, **page)), why)

    def test_words_on_the_picture_count_too(self):
        self.has(self.bad(self.make(pillar="bottom", stage="most", format="image", media=["a.jpg"], on_screen=["Four new clients a month."])), "promising")

    def test_figures_pass_only_with_an_opened_source(self):
        page = dict(pillar="middle", stage="problem", format="carousel", media=["a.jpg", "b.jpg"], caption="It takes 13 minutes.")
        c = {"text": "13 minutes", "source_url": "https://example.com/study", "source_says": "median reply 13 minutes", "opened_on": "2026-12-20"}
        self.assertEqual(self.bad(self.make("c1", claims=[c], **page)), [])
        self.has(self.bad(self.make("c2", claims=[{**c, "opened_on": "2026-08-01"}], **page)), "not opened recently")
        self.has(self.bad(self.make("c3", claims=[{**c, "source_url": ""}], **page)), "no source link")

    def test_top_posts_never_name_us_or_pitch_stage(self):
        self.has(self.bad(self.make("t1", caption="Black Arrow answers.")), "can't name us")
        self.has(self.bad(self.make("t2", stage="most")), "does not belong")
        self.has(self.bad(self.make("t3", stage=["unaware", "problem"])), "does not belong")
        self.has(self.bad(self.make("t4", pillar="bottom", stage="most")), "trial reels are for the top")

    def test_value_posts_teach_and_never_pitch(self):
        v = dict(pillar="value", stage="solution", format="carousel", media=["a.jpg", "b.jpg"], caption="Save this for later.", teaches=["one", "two", "three"])
        self.assertEqual(self.bad(self.make("k1", **v)), [])
        self.has(self.bad(self.make("k2", **{**v, "teaches": ["one"]})), "teach at least three")
        self.has(self.bad(self.make("k3", **{**v, "caption": "Message us to start."})), "don't pitch")
        self.has(self.bad(self.make("k4", **{**v, "caption": "At Black Arrow we know."})), "can't name us")

    def test_keyword_posts_work_in_every_lane_once_live(self):
        tags = {"hook_style": "a", "topic": "b", "look": "c", "offer": "guide"}
        for i, (pl, st) in enumerate([("top", "unaware"), ("value", "solution"), ("middle", "problem"), ("bottom", "product")]):
            d = self.make(f"g{i}", pillar=pl, stage=st, format="image", media=["a.jpg"], caption="Comment GUIDE and it's yours.", keyword={"word": "GUIDE"}, tags=tags, teaches=[1, 2, 3])
            self.assertEqual(self.bad(d, live_keywords=["GUIDE"]), []); self.has(self.bad(d), "isn't switched on")

    def test_wild_has_to_be_new_and_everything_is_tagged(self):
        led = {"posts": {"old": {"id": "old", "tags": {"hook_style": "quiet joke", "topic": "slow replies", "look": "candlelit"}}}}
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
        led = {"posts": {"old": {"id": "old", "hook_key": "still waiting p1", "picture": gate.picture_hash(os.path.join(d, "cover.jpg"))}}}
        b = self.bad(d, ledger=led); self.has(b, "same hook"); self.has(b, "looks the same")

    def test_shipped_settings_are_off(self):
        s = gate.settings(); self.assertFalse(s["trial_reels_on"]); self.assertFalse(s["page_posts_on"])

class Publish(Base):
    def setUp(self):
        super().setUp()
        self.calls, self.fail = [], None
        led = os.path.join(self.q, "ledger.json")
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
        self.assertEqual(json.loads(self.calls[0][1]["trial_params"]), {"graduation_strategy": "SS_PERFORMANCE"})
        n = len(self.calls)
        publish.main(NOW + datetime.timedelta(days=2))
        self.assertEqual(len(self.calls), n)

    def test_page_post_is_never_sent_as_trial(self):
        self.make(pillar="bottom", stage="most", format="carousel", media=["a.jpg", "b.jpg"], caption="Message us.")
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
        with mock.patch.object(gate, "check_repeats", lambda *a: []):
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
        self.assertIsNone(publish.room(t, led(e(4), e(8), e(12), e(24 * 20)), CFG, NOW))
        self.assertIn("5 of 5", publish.room(t, led(e(4), e(8), e(12), e(16), e(20), e(24 * 20)), CFG, NOW))
        self.assertIn("1 of 1", publish.room(pg, led(e(4, "image")), CFG, NOW))

class Learn(unittest.TestCase):
    def posts(self, n, pillar="top"):
        looks, ps, rs = ["candlelit", "daylight"], [], {}
        for i in range(n):
            ps.append({"id": str(i), "pillar": pillar, "at": f"2026-12-{i + 1:02d}T00:00:00+00:00", "tags": {"look": looks[i % 2], "topic": f"t{i}", "hook_style": f"h{i % 5}"}})
            rs[str(i)] = {"day3": 900 + i if i % 2 == 0 else 100 + i}
        return ps, rs

    def test_finds_the_real_winner_only_with_enough_posts(self):
        self.assertEqual(learn.rank(*self.posts(12))["top"]["best"]["look"], "candlelit")
        self.assertFalse(learn.rank(*self.posts(4))["top"]["ready"])

    def test_young_posts_do_not_count(self):
        ps, rs = self.posts(12)
        self.assertFalse(learn.rank(ps, {k: {"score": 5} for k in rs})["top"]["ready"])

    def test_one_lucky_post_is_not_a_winner(self):
        ps, rs = self.posts(12); rs["3"]["day3"] = 99999
        self.assertNotIn("topic", learn.rank(ps, rs)["top"]["best"])

    def test_always_some_wild_and_never_stale(self):
        for n in (0, 4, 12, 24):
            ps, rs = self.posts(n)
            for seed in range(20):
                p = learn.plan(ps, rs, 10, seed)
                self.assertEqual(sum(s["bet"] == "wild" for s in p["next"]), 2)
                self.assertGreaterEqual(len({s["pillar"] for s in p["next"]}), 3)
                self.assertFalse(any(f"look: {s['keep'].get('look')}" in p["resting"] for s in p["next"]))
        self.assertIn("look: candlelit", learn.resting(self.posts(12)[0]))

if __name__ == "__main__":
    unittest.main()
