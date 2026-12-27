# New poster

Three jobs, kept apart on purpose.

1. **Make.** Posts are made and reviewed outside this repo, then added to `v2/queue/<post>/` with a `post.json`.
2. **Gate.** `v2/gate.py` checks tags, words, figures, media, repeats, two separate reviews and approval. One failure holds the post.
3. **Post.** `v2/publish.py` runs on GitHub five times a day and sends at most one passing post per run.

Five pillars: top (viral), value (pure teaching, no pitch), middle, bottom, appreciation.

Safety
- Trial reels start at 2 a day, then 3 after a week, then 5 after two weeks. At least 3 hours between posts.
- If Meta reports spam, limits, a restriction or a bad token, everything stops until a person clears it.
- Reviews and approval are tied to the exact caption, words and media. Any change voids them.
- A run that dies while posting is never retried on its own.
- Both switches in `v2/settings.json` start off.

Run by hand: Actions, "New poster", then `check_token` (read only), `gate_only`, `publish` or `results`.
