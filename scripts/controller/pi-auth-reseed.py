"""Re-seed pi per-account auth.json from a codex CLI auth.json.

`~/.pi-codex-<account>/auth.json` (schema: {"openai-codex": {access, refresh, expires, accountId}})
is DELIBERATELY a separate file from the codex CLI copy in `~/.codex*`/auth.json (schema:
{"tokens": {access_token, refresh_token, account_id}, "auth_mode": ...}). The pi agent dir that owns
it says so: sharing one file invites silent refresh-token clobbering. A `codex login` refreshes ONLY
the codex copy, so after a login pi keeps its stale, expired token until it is re-seeded from it.

Usage:  pi-auth-reseed.py --from-codex-home ~/.codex-github2 --pi-account github2 [--dry-run]

Prints key presence and the derived expiry only. Never prints a token value. Refuses a non-chatgpt
(API-key) source and an already-expired source token.
"""
import argparse
import base64
import datetime
import json
import os
import sys

PROVIDER = "openai-codex"


def jwt_claims(token: str) -> dict:
    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("not a JWT (expected 3 dot-separated segments)")
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    return json.loads(base64.urlsafe_b64decode(payload))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-codex-home", required=True, help="e.g. ~/.codex-github2")
    ap.add_argument("--pi-account", required=True, help="e.g. github2 -> ~/.pi-codex-github2")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    src = os.path.join(os.path.expanduser(args.from_codex_home), "auth.json")
    dst_dir = os.path.expanduser("~/.pi-codex-" + args.pi_account)
    dst = os.path.join(dst_dir, "auth.json")

    if not os.path.exists(src):
        print(f"REFUSED: source {src} does not exist", file=sys.stderr)
        return 2
    src_data = json.load(open(src))

    # Only OAuth-mode codex logins carry refreshable tokens.
    if src_data.get("auth_mode") != "chatgpt":
        print(f"REFUSED: {src} auth_mode={src_data.get('auth_mode')!r}, expected 'chatgpt' (an API key cannot refresh)",
              file=sys.stderr)
        return 2
    tokens = src_data.get("tokens") or {}
    access = tokens.get("access_token")
    refresh = tokens.get("refresh_token")
    account_id = tokens.get("account_id")
    if not (access and refresh):
        print("REFUSED: source has no tokens.access_token/refresh_token", file=sys.stderr)
        return 2

    claims = jwt_claims(access)
    exp = claims.get("exp")
    if not exp:
        print("REFUSED: source access token has no exp claim, cannot derive expires", file=sys.stderr)
        return 2
    expires_ms = int(exp) * 1000

    now = datetime.datetime.now(datetime.UTC)
    exp_dt = datetime.datetime.fromtimestamp(int(exp), datetime.UTC)
    new_block = {"type": "oauth", "access": access, "refresh": refresh,
                 "expires": expires_ms, "accountId": account_id}

    existing = {}
    if os.path.exists(dst):
        try:
            existing = json.load(open(dst))
        except Exception:
            existing = {}

    print(f"source      : {src} (auth_mode={src_data.get('auth_mode')}, last_refresh={src_data.get('last_refresh')})")
    print(f"target      : {dst}{' (ABSENT, will create)' if not existing else ''}")
    old = (existing.get(PROVIDER) or {}).get("expires")
    if old:
        oexp = old / 1000 if old > 1e12 else old
        print(f"  old expires: {datetime.datetime.fromtimestamp(oexp, datetime.UTC).isoformat()}")
    print(f"  new expires: {exp_dt.isoformat()}  ({'LIVE' if exp_dt > now else 'ALREADY EXPIRED'})")
    print(f"  access/refresh/accountId: {'all present' if (access and refresh and account_id) else 'INCOMPLETE'} "
          f"(values not printed)")

    if exp_dt <= now:
        print("REFUSED: the source access token is itself expired; log in again with the codex CLI first",
              file=sys.stderr)
        return 2

    if args.dry_run:
        print("dry-run: nothing written")
        return 0

    # Keep any other providers already in the file; replace only ours.
    merged = dict(existing)
    merged[PROVIDER] = new_block
    os.makedirs(dst_dir, mode=0o700, exist_ok=True)
    os.chmod(dst_dir, 0o700)
    tmp = dst + ".tmp"
    old_umask = os.umask(0o077)
    try:
        with open(tmp, "w") as fh:
            json.dump(merged, fh, indent=2)
            fh.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, dst)
    finally:
        os.umask(old_umask)
    print(f"WROTE {dst} (mode 0600)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
