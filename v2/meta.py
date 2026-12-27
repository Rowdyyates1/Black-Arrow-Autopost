"""Talks to Meta. Never prints the token."""
import json, os, time, urllib.error, urllib.parse, urllib.request

BASE = "https://graph.facebook.com/" + os.environ.get("GRAPH_VERSION", "v24.0")
# Meta says stop: too many calls, spam suspicion, daily limit, account restricted, bad token
STOP_CODES = {4, 9, 17, 25, 32, 190, 368, 613}
STOP_SUBCODES = {2207042, 2207050, 2207051}
FETCH_SUBCODES = {2207003, 2207052}


class MetaError(RuntimeError):
    def __init__(self, status, body):
        try:
            e = json.loads(body).get("error", {})
        except ValueError:
            e = {}
        self.status, self.code, self.subcode = status, e.get("code"), e.get("error_subcode")
        msg = str(e.get("error_user_msg") or e.get("message") or "no detail")
        tok = os.environ.get("IG_ACCESS_TOKEN") or "\0"
        super().__init__(f"HTTP {status} code {self.code}/{self.subcode}: {msg.replace(tok, '[token]')[:300]}")

    @property
    def stop(self):
        return self.subcode in STOP_SUBCODES or (self.code in STOP_CODES and self.subcode not in FETCH_SUBCODES)


def call(method, path, **params):
    params["access_token"] = os.environ["IG_ACCESS_TOKEN"]
    data = urllib.parse.urlencode(params)
    url = f"{BASE}/{path}"
    req = urllib.request.Request(url, data=data.encode(), method="POST") if method == "POST" \
        else urllib.request.Request(f"{url}?{data}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise MetaError(e.code, e.read().decode("utf-8", "ignore")) from None

def get(path, **p):
    return call("GET", path, **p)

def post(path, **p):
    return call("POST", path, **p)

def reachable(url, tries=20, delay=6):
    for _ in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=30) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(delay)
    return False

def container(uid, **p):
    for i in range(4):
        try:
            return post(f"{uid}/media", **p)["id"]
        except MetaError as e:
            if e.subcode in FETCH_SUBCODES and i < 3:
                time.sleep(12)
                continue
            raise

def ready(cid, tries=60, delay=6):
    for _ in range(tries):
        s = get(cid, fields="status_code,status")
        if s.get("status_code") == "FINISHED":
            return
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the file: {str(s.get('status'))[:200]}")
        time.sleep(delay)
    raise RuntimeError("Instagram took too long to process the file")
