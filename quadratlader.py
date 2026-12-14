#!/usr/bin/env python3
"""quadratlader: keep a local copy of your Moodle course files.

Unofficial helper tool, not a project of TH Mannheim.
Just run `quadratlader`. The first run asks you to log in and remembers the
target folder; later runs only fetch what is new. Nothing is ever overwritten:
when a file changes in Moodle, the new version is saved next to the old one.

    quadratlader                        # sync all courses
    quadratlader --courses MA1 3909     # only these courses (ID or part of the name)
    quadratlader --list                 # show enrolled courses
    quadratlader logout                 # forget the stored token
"""
import argparse
import getpass
import http.client
import json
import os
import platform
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

__version__ = "1.1.0"

BASE = "https://moodle.hs-mannheim.de"
LEGACY_TOKEN = Path.home() / ".moodle_token"
WORKERS = 4
# Boilerplate pages Moodle attaches to courses (German "privacy policy" / "imprint").
SKIP = re.compile(r"Datenschutz|Impressum|privacy|imprint", re.I)
_BAD_CHARS = re.compile(r'[\x00-\x1f\\/:*?"<>|]+')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)
_print_lock = threading.Lock()


class TokenInvalid(RuntimeError):
    pass


def say(*args):
    with _print_lock:
        print(*args, flush=True)


# --- local state -----------------------------------------------------------

def config_dir(system=None, env=None, home=None):
    """Per-user config folder for the given OS."""
    system = system or platform.system()
    env = os.environ if env is None else env
    home = home or Path.home()
    if system == "Windows":
        base = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    elif system == "Darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    return base / "quadratlader"


def token_path(system=None, env=None, home=None):
    return config_dir(system, env, home) / "token"


def read_token(*paths):
    for p in paths:
        try:
            token = p.read_text(encoding="utf-8").strip()
        except OSError:
            continue
        if token:
            return token
    return None


def save_token(path, token):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(token)
    try:
        os.chmod(path, 0o600)  # an existing file would otherwise keep its old mode
    except OSError:
        pass  # file systems without POSIX permissions


def load_config(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


# --- file names ------------------------------------------------------------

def safe_name(name, limit=120):
    """Return a file name that is valid on Windows, macOS and Linux."""
    name = _BAD_CHARS.sub("_", name).strip(" .")
    stem, ext = os.path.splitext(name)
    if len(name) > limit:
        if len(ext) > 20:
            stem, ext = name, ""
        name = stem[: limit - len(ext)].rstrip(" .") + ext
    name = name or "_"
    return "_" + name if _RESERVED.match(name) else name


def target_path(course_dir, section_name, filepath, filename):
    parts = [safe_name(section_name)]
    parts += [safe_name(p) for p in filepath.split("/") if p]
    parts.append(safe_name(filename))
    return course_dir.joinpath(*parts)


def updated_name(path, timestamp):
    """Name for a newer version of a file, e.g. 'Skript (updated 2026-12-20).pdf'."""
    day = datetime.fromtimestamp(timestamp, timezone.utc).strftime("%Y-%m-%d")
    return path.with_name(f"{path.stem} (updated {day}){path.suffix}")


def changed_in_moodle(path, size, timemodified):
    """True if Moodle has a different, newer version than the local file."""
    if not size or not timemodified:
        return False
    st = path.stat()
    return st.st_size != size and timemodified > st.st_mtime + 1


def select_courses(courses, wanted):
    """Return (matching courses, selectors without a match); all courses if wanted is empty."""
    if not wanted:
        return courses, []
    chosen, unmatched = [], []
    for w in wanted:
        hits = [c for c in courses
                if (w.isdigit() and c["id"] == int(w)) or w.lower() in c["shortname"].lower()]
        if not hits:
            unmatched.append(w)
        chosen += [c for c in hits if c not in chosen]
    return chosen, unmatched


# --- network ---------------------------------------------------------------

def _ssl_context():
    # Certificate verification always stays on; only the source of CA certificates changes.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    # python.org installs on macOS ship without CA certificates.
    if sys.platform == "darwin" and Path("/etc/ssl/cert.pem").exists():
        return ssl.create_default_context(cafile="/etc/ssl/cert.pem")
    return ssl.create_default_context()


_TRANSIENT = (http.client.IncompleteRead, ConnectionError, TimeoutError, urllib.error.URLError)


def _retry(fn, attempts=3):
    for i in range(attempts):
        try:
            return fn()
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == attempts - 1:
                raise
        except _TRANSIENT as e:
            if isinstance(getattr(e, "reason", None), ssl.SSLError):
                raise  # certificate problems are not transient
            if i == attempts - 1:
                raise RuntimeError("connection to Moodle dropped repeatedly") from None
        time.sleep(2 * (i + 1))  # brief pause, then try again


def post(url, data, ctx):
    body = urllib.parse.urlencode(data).encode()

    def once():
        with urllib.request.urlopen(url, body, timeout=60, context=ctx) as r:
            return json.loads(r.read().decode())
    return _retry(once)


def login(base, ctx, path):
    print(f"Log in to {base} (your password is not stored, only a token).")
    user = input("Moodle username: ").strip()
    pw = getpass.getpass("Password (hidden): ")
    res = post(f"{base}/login/token.php",
               {"username": user, "password": pw, "service": "moodle_mobile_app"}, ctx)
    if "token" not in res:
        raise RuntimeError(f"login failed: {res.get('error', 'unexpected response')}")
    save_token(path, res["token"])
    print(f"Logged in. Token saved to {path}\n")
    return res["token"]


def api(base, ctx, token, fn, **params):
    res = post(f"{base}/webservice/rest/server.php",
               {"wstoken": token, "wsfunction": fn, "moodlewsrestformat": "json", **params}, ctx)
    if isinstance(res, dict) and res.get("exception"):
        if res.get("errorcode") == "invalidtoken":
            raise TokenInvalid("the stored token is no longer valid, run `quadratlader login`")
        raise RuntimeError(f"{fn}: {res.get('message')}")
    return res


def fetch(url, token, target, timemodified, ctx):
    part = target.with_name(target.name + ".part")
    sep = "&" if "?" in url else "?"

    def once():
        with urllib.request.urlopen(f"{url}{sep}token={token}", timeout=120,
                                    context=ctx) as r, open(part, "wb") as f:
            while chunk := r.read(1 << 16):
                f.write(chunk)
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        _retry(once)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    if timemodified:  # local date = Moodle date, so later changes can be recognised
        os.utime(target, (timemodified, timemodified))


# --- sync ------------------------------------------------------------------

def plan_course(base, ctx, token, course, out):
    """List (kind, target, url, timemodified) for files to fetch, and the count of unchanged ones."""
    jobs, unchanged = [], 0
    course_dir = out / safe_name(course["shortname"])
    for section in api(base, ctx, token, "core_course_get_contents", courseid=course["id"]):
        sec_name = section.get("name") or f"Section {section.get('section')}"
        for mod in section.get("modules", []):
            if mod.get("modname") not in ("resource", "folder"):
                continue
            for c in mod.get("contents", []):
                name = c.get("filename")
                if c.get("type") != "file" or not name or SKIP.search(name):
                    continue
                url = c.get("fileurl", "")
                if not url.startswith(base + "/"):  # never send the token to another host
                    continue
                target = target_path(course_dir, sec_name, c.get("filepath", "/"), name)
                ts = c.get("timemodified") or 0
                if not target.exists():
                    jobs.append(("new", target, url, ts))
                elif changed_in_moodle(target, c.get("filesize"), ts):
                    newer = updated_name(target, ts)
                    if newer.exists():
                        unchanged += 1
                    else:
                        jobs.append(("updated", newer, url, ts))
                else:
                    unchanged += 1
    return jobs, unchanged


def sync(base, ctx, token, courses, out):
    counts = {"new": 0, "updated": 0, "unchanged": 0, "failed": 0}
    jobs = []
    for course in courses:
        try:
            course_jobs, unchanged = plan_course(base, ctx, token, course, out)
        except TokenInvalid:
            raise
        except RuntimeError as e:  # e.g. no access to this course: try the next one
            say(f"  ! {course['shortname']}: {e}")
            counts["failed"] += 1
            continue
        jobs += course_jobs
        counts["unchanged"] += unchanged
    if jobs:
        say(f"Fetching {len(jobs)} file(s) ...")

    def run_job(job):
        kind, target, url, ts = job
        rel = target.relative_to(out)
        try:
            fetch(url, token, target, ts, ctx)
        except Exception as e:  # per-file failure: report it and carry on
            say(f"  ! {rel}: {e}")
            return "failed"
        say(f"  {'+' if kind == 'new' else '~'} {rel}")
        return kind

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for result in pool.map(run_job, jobs):
            counts[result] += 1
    return counts


def resolve_out(args, cfg):
    if args.out:
        return args.out.expanduser().resolve()
    if cfg.get("out"):
        return Path(cfg["out"])
    return Path("Moodle").resolve()


def get_token(base, ctx, tpath, interactive, force_login=False):
    token = None if force_login else read_token(tpath, LEGACY_TOKEN)
    if token:
        return token
    if not interactive:
        sys.exit("Not logged in. Run `quadratlader login` in a terminal first.")
    return login(base, ctx, tpath)


def run(args):
    ctx = _ssl_context()
    cdir = config_dir()
    tpath, cpath = cdir / "token", cdir / "config.json"
    cfg = load_config(cpath)
    base = (args.base_url or cfg.get("base_url") or BASE).rstrip("/")
    if not base.startswith("https://"):
        sys.exit("Error: --base-url must start with https://")
    interactive = sys.stdin.isatty()

    if args.command == "logout":
        for p in (tpath, LEGACY_TOKEN):
            p.unlink(missing_ok=True)
        print("Logged out: token deleted. You can also revoke it in Moodle "
              "under Preferences > Security keys.")
        return
    if args.command == "login":
        login(base, ctx, tpath)
        return

    token = get_token(base, ctx, tpath, interactive)
    try:
        uid = api(base, ctx, token, "core_webservice_get_site_info")["userid"]
    except TokenInvalid:
        if not interactive:
            raise
        print("Your Moodle session expired, please log in again.")
        token = get_token(base, ctx, tpath, interactive, force_login=True)
        uid = api(base, ctx, token, "core_webservice_get_site_info")["userid"]
    courses = api(base, ctx, token, "core_enrol_get_users_courses", userid=uid)

    if args.list:
        for c in courses:
            print(f"{c['id']:>6}  {c['shortname']}  {c.get('fullname', '')}")
        return

    out = resolve_out(args, cfg)
    if cfg.get("out") != str(out) or (args.base_url and cfg.get("base_url") != base):
        cfg.update(out=str(out), **({"base_url": base} if args.base_url else {}))
        save_config(cpath, cfg)
    courses, unmatched = select_courses(courses, args.courses)
    for w in unmatched:
        print(f"No enrolled course matches: {w}")
    print(f"Syncing {len(courses)} course(s) into {out}")

    c = sync(base, ctx, token, courses, out)
    if c["new"] or c["updated"] or c["failed"]:
        print(f"\nDone: {c['new']} new, {c['updated']} updated, "
              f"{c['unchanged']} unchanged, {c['failed']} failed.")
    else:
        print(f"Everything is up to date ({c['unchanged']} files).")
    if c["failed"]:
        sys.exit(1)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows consoles: never crash on non-ASCII names
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(
        prog="quadratlader",
        description="Keep a local copy of your Moodle course files "
                    "(unofficial, not a project of TH Mannheim).")
    p.add_argument("command", nargs="?", choices=["sync", "download", "login", "logout"], default="sync",
                   help="sync (default): fetch new files, logging in first if needed; "
                        "login: log in again; logout: delete the stored token")
    p.add_argument("--courses", nargs="+", metavar="ID|NAME",
                   help="course IDs or parts of the short name (default: all enrolled)")
    p.add_argument("--out", type=Path,
                   help="target folder, remembered for next time (default: ./Moodle)")
    p.add_argument("--list", action="store_true", help="only list enrolled courses")
    p.add_argument("--base-url", help=f"Moodle address, remembered (default: {BASE})")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)
    if args.command == "download":  # old name of "sync"
        args.command = "sync"
    if args.base_url and not args.base_url.startswith("https://"):
        p.error("--base-url must start with https://")
    try:
        run(args)
    except KeyboardInterrupt:
        sys.exit("\nStopped. Finished files are kept; run again to continue.")
    except (RuntimeError, OSError, ValueError, http.client.HTTPException) as e:
        sys.exit(f"Error: {e}")  # OSError covers URLError/HTTPError


if __name__ == "__main__":
    main()
