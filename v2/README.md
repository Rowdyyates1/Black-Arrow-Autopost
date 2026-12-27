# New poster

Three jobs, kept apart on purpose.

1. **Make.** Posts are made and reviewed outside this repo. Each one is a folder with a `post.json`, its media, `captions.json` and `sound.json`.
2. **Gate.** `v2/gate.py` checks the finished files. One failure holds the post.
3. **Post.** `v2/publish.py` runs on GitHub five times a day and sends at most one passing post per run.

**This repo is public.** The queue, results, plan and client names live in a private folder (`v2/private`, or `POSTER_PRIVATE`) that is never committed here. Without it, nothing goes out. Run logs here are public too, so they only say hold or pass. The reasons go in the private folder.

## The gate

Two kinds of finding:
- **Hold.** Platform rules, truth, safety, broken files. Never goes out like that.
- **Flag.** Style rules. Fix it, or the second reviewer writes down why it is fine for this post.

| File | What it checks |
|---|---|
| `gate.py` | tags, sources for every figure, promises, repeats, two separate reviews, approval |
| `copy_rules.py` | one ask, no strings attached, clickbait, greetings, trade talk, sentence and caption length, client results |
| `look.py` | reads the words on the finished picture: size, contrast, place, spelling, borders, words on black, AI label |
| `cuts.py` | shot length, dead air, captions against what is said, clicks, endings, voice over music |
| `sound.py` | run once where the reel is made. Listens to it and writes `sound.json`, tied to that exact file |

AI: every post says what AI made. Anything realistic must carry the label, which goes to Instagram with the post and is read back after. If the label can't be seen, everything stops. Not sure means held.

## Learning

`v2/learn.py` runs after each daily results pull.
- Main score is sends per reach at 3 days. Trial reels are only compared with trial reels, at a similar length.
- A choice needs 16 to 33 posts over 3 weeks, then has to win again on 5 fresh posts. It can't win by hurting skips, watch time, likes, saves or follows.
- In 60 made-up accounts per case, posting 3 a day, it found a choice that doubled sends 98% of the time, in about 8 weeks. It named a false winner in 0 to 5% of them.
- Out of 20 slots: 13 play the odds, 4 test what we know least about, 2 are wild cards on trial reels, 1 is random.
- Same hook rests 30 days, same angle 14, same layout 7. The same picture never comes back.

## Safety

- Trial reels start at 2 a day, then 3 after a week. Same day trials have to be really different. A person shares the winners to the page.
- At least 3 hours between posts.
- Account Status has to be checked by a person every week, and again if reach drops. If not, nothing goes out.
- If Meta reports spam, limits, a restriction or a bad token, everything stops until a person clears it.
- Reviews and approval are tied to the whole post. Any change voids them.
- A run that dies while posting is never retried on its own.
- Both switches in `v2/settings.json` start off.

Run by hand: Actions, "New poster", then `check_token` (read only), `gate_only`, `publish` or `results`.
