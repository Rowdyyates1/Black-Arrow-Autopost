#!/usr/bin/env python3
"""Read only. Says whether the Meta token works. Posts nothing, prints no secrets."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import meta

def main():
    uid, ok = os.environ.get("IG_USER_ID", ""), True
    try:
        me = meta.get(uid, fields="username,media_count,followers_count")
        print(f"Account: @{me.get('username')}, {me.get('followers_count')} followers, {me.get('media_count')} posts")
        if (me.get("username") or "").lower() != "goblackarrow":
            print("PROBLEM: this is not @goblackarrow"); ok = False
    except meta.MetaError as e:
        print(f"PROBLEM reading the account: {e}")
        ok = False
        try:
            for p in meta.get("me/accounts", fields="name,instagram_business_account{id,username}").get("data", []):
                ig = p.get("instagram_business_account") or {}
                print(f"  Page {p.get('name')}: Instagram @{ig.get('username')}, account number match: {ig.get('id') == uid}, number to use: {ig.get('id')}")
        except meta.MetaError as e2:
            print(f"  Pages: {e2}")
    try:
        have = {p["permission"] for p in meta.get("me/permissions").get("data", []) if p.get("status") == "granted"}
        for need in ("instagram_basic", "instagram_content_publish", "pages_read_engagement", "pages_show_list", "instagram_manage_insights"):
            print(f"{'yes' if need in have else 'MISSING'}  {need}")
            ok &= need in have
    except meta.MetaError as e:
        print(f"Permissions: {e}")
    try:
        q = meta.get(f"{uid}/content_publishing_limit", fields="quota_usage,config")["data"][0]
        print(f"Posts used in the last day: {q.get('quota_usage')} of {(q.get('config') or {}).get('quota_total')}")
    except (meta.MetaError, KeyError, IndexError) as e:
        print(f"PROBLEM reading the posting limit: {e}"); ok = False
    print("TOKEN WORKS" if ok else "TOKEN NOT READY")
    return 0 if ok else 1

if __name__ == "__main__":
    sys.exit(main())
