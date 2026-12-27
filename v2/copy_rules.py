"""Rules for the words: caption, words on the picture, and words that are said.

Two kinds of finding:
    hold   never goes out like this
    flag   a style rule. Goes out only if the second reviewer writes down why it is fine
Every function returns a list of (rule, message). A rule that starts with "?" is a flag.
"""
import re

SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")
WORD = re.compile(r"[A-Za-z0-9$%][\w'\u2019$%.,/-]*")

REQUIRES = (r"\b(follow|like|share|tag|subscribe)\b[^.\n]{0,40}\bto (get|unlock|receive|see|claim|access|win|enter|download)\b"
            r"|\b(follow|like|share|tag)\b[^.\n]{0,40}\b(and|then) (i|we)('|\u2019)?( wi)?ll (send|dm|share|give)\b"
            r"|\bmust (be )?follow(ing)?\b|\bfollowers only\b|\bonly (for|to) (my |our )?followers\b|\bgiveaway\b|\benter to win\b|\bwin a\b"
            r"|\btag \w+ (friends|people|others)\b|\blike and (comment|share|follow)\b|\b(for|in exchange for) a (follow|like|share)\b")
GREETING = (r"^\W*(hey|hi|hello|yo|welcome|what('|\u2019)?s up|good (morning|afternoon|evening)|happy \w+day|greetings|my name is"
            r"|(i('|\u2019)m|i am|this is) \w+ (\w+ )?(from|with|at)\b)\b")
CLICKBAIT = (r"\byou won('|\u2019)?t believe\b|\bthis one (weird |simple )?trick\b|\bwhat happen(s|ed) next\b|\bwill (shock|blow|surprise) you\b"
             r"|\bblow your mind\b|\bmind.?blowing\b|\b(doctors|lawyers|agencies) hate\b|\b(nobody|no one)('|\u2019)?s? (is )?(talk(s|ing)|tell(s|ing) you) about\b"
             r"|\bdon('|\u2019)?t want you to know\b|\b(wait|watch) (for it|(till|until|to) the end)\b|\bthe secret (to|that|they)\b")
SLOP = (r"\b(delve\w*|seamless\w*|robust|leverag\w+|landscape|realm|tapestry|testament|harness\w*|holistic\w*|cutting.?edge|streamlin\w+|empower\w*"
        r"|foster\w*|ever.?(evolving|changing)|fast.?paced|in today('|\u2019)s|let('|\u2019)s dive|dive in(to)?|here('|\u2019)s the thing|the truth is"
        r"|at the end of the day|it('|\u2019)s worth noting|unpack|navigat(e|ing) the)\b")
NOT_X = (r"\bnot (just |only |about |because )?[^.,;\n]{2,45}[,.;] ?(it('|\u2019)s|it is|they('|\u2019)re|this is|but)\b"
         r"|\b(isn|aren|wasn|don|doesn)('|\u2019)?t\b[^.,;\n]{2,45}[,.;] ?(it('|\u2019)s|it is|they('|\u2019)re|that('|\u2019)s)\b|\bless \w+, more \w+\b")
JARGON = (r"\b(roas|cpl|cpa|cpc|ctr|cac|ltv|kpis?|mqls?|sqls?|crm|seo|sem|ppc|a2p|apis?|saas|b2b|b2c|cta|funnels?|omni.?channel|lead magnets?|nurtur\w+"
          r"|synerg\w+|pain points?|value props?\w*|touch.?points?|conversion rates?|attribution|retarget\w+|remarket\w+|optimi[sz]\w+|ecosystems?"
          r"|stakeholders?|scalab\w+|bandwidth|low.?hanging fruit|tech stacks?|growth infrastructure|top of funnel|impressions)\b")
STATUS = (r"\b(your|are you|if you('|\u2019)?(re| are)|do you have|you have|suffering (from|with))\b[^.?\n]{0,25}\b(injur\w+|diagnos\w+|diabet\w+|cancer"
          r"|depress\w+|anxiety|addict\w+|overweight|obes\w+|disab\w+|in pain|debts?|bankrupt\w*|broke|arrest\w*|dui|divorc\w+|lawsuit|being sued|credit score)\b")
RESULT = (r"\b(our|a|one|this) (client|patient|customer|firm|practice|clinic)s? (went|got|saw|booked|made|doubled|grew|added|closed|signed)\b"
          r"|\bwe (helped|grew|took|doubled|booked|tripled) (a|an|one|our|this|their)\b")

# one entry per kind of ask. Read at the start of a clause, so "missed calls" or "follow up" don't count
ASKS = {
    "follow": r"(?i:follow)\b(?! (?i:up|through|these|the|this|that|a)\b)(?!-)",
    "save": r"(?i:save) (?i:this|it|the post|for later)\b",
    "send": r"(?i:send|share|forward) (?i:this|it|the post)\b|(?i:tag) (?i:a|an|your|someone|the)\b|(?i:pass) (?i:this|it) (?i:on|along)\b",
    "message": r"(?i:comment|reply|dm|message|text|email|write)\b (?i:us|me|below|with|the word)\b|(?i:comment|reply|dm|message|text|send)\b(?i: us| me)? [\"\u201c']?[A-Z]{3,}\b",
    "book": r"(?i:book|schedule|reserve|request|claim|grab|get) (?i:a|an|your)\b (?:\S+ ){0,3}?(?i:call|audit|check|review|seat|spot|demo|consult\w*|time|slot)\b",
    "call": r"(?i:call) (?i:us|me|now|today|our)\b",
    "visit": r"(?i:visit|go to|head to|tap|click|see|check out|hit) (?i:our |the |my )?(?i:link|site|website|bio|page|profile)\b|(?i:link in) (?i:our |the |my )?(?i:bio)\b",
    "sign up": r"(?i:sign up|register|subscribe|join|download)\b",
}


def _hit(rx, text):
    m = re.search(rx, text, re.I)
    return m.group(0).strip() if m else None

def words(text):
    return WORD.findall(text or "")

def sentences(text):
    text = re.sub(r"#\w+", "", text or "")
    return [s for s in (x.strip() for x in SENTENCE.split(text)) if words(s)]

def asks(text):
    """Every different kind of ask in the text."""
    got = set()
    for clause in re.split(r"[.!?\n:;,]|\b(?:and|or|then|so|please|just)\b", text or "", flags=re.I):
        c = clause.strip(" \"'\u201c\u201d")
        for kind, rx in ASKS.items():
            if re.match(rx, c):
                got.add(kind)
    return got

def acronyms(text, known):
    """Capital letter words, skipping lines that are set in all capitals as a design choice."""
    out = []
    for line in (text or "").split("\n"):
        if not re.search(r"[a-z]", line):
            continue
        out += [w for w in re.findall(r"\b[A-Z]{2,6}s?\b", line) if w.rstrip("s") not in known and w not in known]
    return sorted(set(out))


def check(post, cfg, written, spoken=""):
    """written: caption plus everything on the picture. spoken: what is said in the video."""
    bad, cap, everything = [], post.get("caption") or "", written + "\n" + spoken
    fmt, slides = post.get("format"), post.get("slides") or []
    m = _hit(REQUIRES, everything)
    if m:
        bad.append(("no_strings", f"asks for a follow, like or share before giving something, or runs a prize: '{m}'"))
    kinds = asks(written) | asks(spoken)
    if len(kinds) > 1:
        bad.append(("one_ask", f"asks for {len(kinds)} different things: {', '.join(sorted(kinds))}"))
    m = _hit(CLICKBAIT, everything)
    if m:
        bad.append(("clickbait", f"reads like clickbait: '{m}'"))
    m = _hit(STATUS, everything)
    if m:
        bad.append(("status" if post.get("boost") else "?status", f"talks about the viewer's own health, money or legal trouble: '{m}'"))
    m = _hit(RESULT, everything)
    if m and not post.get("uses_client_result"):
        bad.append(("hidden_result", f"sounds like a client result but isn't marked as one: '{m}'"))

    # plain words
    explained = {k.lower(): v for k, v in (post.get("explained") or {}).items()}
    ok = lambda term: (explained.get(term.lower()) or "\0").lower() in everything.lower()
    keyword = (post.get("keyword") or {}).get("word")
    jargon = {x.group(0).lower() for x in re.finditer(JARGON, everything, re.I)}
    short = {a for a in acronyms(everything, set(cfg["known_terms"]) | {keyword}) if a.lower() not in jargon}
    for term in sorted(jargon) + sorted(short):
        if not ok(term):
            bad.append(("plain_words", f"trade talk that isn't explained in the post: '{term}'"))
    m = _hit(SLOP, written)
    if m:
        bad.append(("?filler", f"a word that reads as written by AI: '{m}'"))
    m = _hit(NOT_X, written)
    if m:
        bad.append(("?not_x", f"the 'not this, it's that' pattern: '{m}'"))

    # length
    lens = [len(words(s)) for s in sentences(cap) + [s for t in slides for s in sentences(t)]]
    if lens and max(lens) > 25:
        bad.append(("?sentence", f"has a {max(lens)} word sentence, 25 is the most"))
    if lens and sum(lens) / len(lens) > 16:
        bad.append(("?sentence_average", f"sentences average {sum(lens) / len(lens):.0f} words, 16 is the most"))
    n = len(words(re.sub(r"#\w+", "", cap)))
    if fmt == "carousel" and n > 60:
        bad.append(("?caption_length", f"caption is {n} words, 60 is the most for a carousel"))
    if fmt in ("reel", "trial_reel") and not 30 <= n <= 90:
        bad.append(("?caption_length", f"caption is {n} words, reels do best at 30 to 90"))
    first = next((l.strip() for l in cap.split("\n") if l.strip()), "")
    first = (sentences(first) or [first])[0]
    if re.search(GREETING, first, re.I):
        bad.append(("greeting", f"opens with a greeting: '{first[:40]}'"))
    if len(words(first)) > 12:
        bad.append(("?first_line", f"first line is {len(words(first))} words, 12 is the most"))
    if fmt == "carousel":
        for i, t in enumerate(slides):
            c = len(words(t))
            if i == 0 and not 6 <= c <= 16:
                bad.append(("?slide_words", f"cover has {c} words, needs 6 to 16"))
            elif c > 30:
                bad.append(("?slide_words", f"slide {i + 1} has {c} words, 30 is the most"))
    return bad


def check_proof(post, cfg, written):
    """Client results and testimonials."""
    bad, low = [], written.lower()
    has = lambda t: bool(str(t or "").strip()) and str(t).lower() in low
    if post.get("uses_client_result"):
        if not cfg["client_results_ok"]:
            bad.append(("client_result", "client results aren't approved for use yet"))
        r = post.get("result_context") or {}
        if not has(r.get("period")):
            bad.append(("client_result", "a client result has to say its time frame inside the post"))
        if not has(r.get("typical")):
            bad.append(("client_result", "a client result has to say what is typical inside the post"))
    t = post.get("testimonial")
    if t:
        if t.get("real") is not True or not t.get("ok_where"):
            bad.append(("testimonial", "a testimonial has to be real, with a record of written permission"))
        tie = t.get("tie")
        if tie is None:
            bad.append(("testimonial", "says nothing about ties to us. Write 'none' if there are none"))
        elif tie != "none":
            shown = "\n".join(list(post.get("on_screen") or []) + list(post.get("slides") or [])).lower()
            if tie.lower() not in shown or tie.lower() not in (post.get("caption") or "")[:125].lower():
                bad.append(("testimonial", "the tie to us has to be on screen and early in the caption"))
    if post.get("uses_client_result") or t or post.get("client_field"):
        s = post.get("state_review") or {}
        if post.get("client_field") not in ("law", "medical", "other"):
            bad.append(("state_rules", "say what field the client is in: law, medical or other"))
        elif post["client_field"] != "other" and not (s.get("by") and s.get("state") and s.get("on")):
            bad.append(("state_rules", "a law or medical client has to be checked against state rules first"))
    return bad
