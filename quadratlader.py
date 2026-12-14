#!/usr/bin/env python3
"""quadratlader: download the files of your Moodle courses via the web service API.

Unofficial helper tool, not a project of TH Mannheim.
Existing files are skipped, never overwritten.
Layout: <out>/<course short name>/<section>/<file>

    quadratlader login                  # once; stores only the token
    quadratlader --list                 # show enrolled courses
    quadratlader --courses MA1 3909     # only these courses (ID or part of the name)
    quadratlader                        # download all courses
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
import time
import urllib.parse
import urllib.request
from pathlib import Path

__version__ = "1.0.0"

BASE = "https://moodle.hs-mannheim.de"
LEGACY_TOKEN = Path.home() / ".moodle_token"
# Boilerplate pages Moodle attaches to courses (German "privacy policy" / "imprint").
SKIP = re.compile(r"Datenschutz|Impressum|privacy|imprint", re.I)
_BAD_CHARS = re.compile(r'[\x00-\x1f\\/:*?"<>|]+')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)


def token_path(system=None, env=None, home=None):
    """Per-user config location of the token file for the given OS."""
    system = system or platform.system()
    env = os.environ if env is None else env
    home = home or Path.home()
    if system == "Windows":
        base = Path(env.get("APPDATA") or home / "AppData" / "Roaming")
    elif system == "Darwin":
        base = home / "Library" / "Application Support"
    else:
        base = Path(env.get("XDG_CONFIG_HOME") or home / ".config")
    return base / "quadratlader" / "token"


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


def post(url, data, ctx, attempts=3):
    body = urllib.parse.urlencode(data).encode()
    for i in range(attempts):
        try:
            with urllib.request.urlopen(url, body, timeout=60, context=ctx) as r:
                return json.loads(r.read().decode())
        except (http.client.IncompleteRead, ConnectionError, TimeoutError):
            if i == attempts - 1:  # truncated response: wait briefly, then retry
                raise RuntimeError("connection to Moodle dropped repeatedly") from None
            time.sleep(2 * (i + 1))


def login(base, ctx, path):
    user = input("Moodle username: ").strip()
    pw = getpass.getpass("Password (hidden): ")
    res = post(f"{base}/login/token.php",
               {"username": user, "password": pw, "service": "moodle_mobile_app"}, ctx)
    if "token" not in res:
        raise RuntimeError(f"login failed: {res.get('error', 'unexpected response')}")
    save_token(path, res["token"])
    print(f"Token saved to {path}")


def api(base, ctx, token, fn, **params):
    res = post(f"{base}/webservice/rest/server.php",
               {"wstoken": token, "wsfunction": fn, "moodlewsrestformat": "json", **params}, ctx)
    if isinstance(res, dict) and res.get("exception"):
        raise RuntimeError(f"{fn}: {res.get('message')}")
    return res


def download_course(base, ctx, token, course, out):
    new = skipped = failed = 0
    short = safe_name(course["shortname"])
    for section in api(base, ctx, token, "core_course_get_contents", courseid=course["id"]):
        sec_name = section.get("name") or f"Section {section.get('section')}"
        for mod in section.get("modules", []):
            if mod.get("modname") not in ("resource", "folder"):
                continue
            for c in mod.get("contents", []):
                name = c.get("filename")
                if c.get("type") != "file" or not name or SKIP.search(name):
                    continue
                target = target_path(out / short, sec_name, c.get("filepath", "/"), name)
                if target.exists():
                    skipped += 1
                    continue
                url = c.get("fileurl", "")
                if not url.startswith(base + "/"):  # never send the token to another host
                    failed += 1
                    print(f"  ! {name}: file URL is not on {base}")
                    continue
                part = target.with_name(target.name + ".part")
                try:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    sep = "&" if "?" in url else "?"
                    with urllib.request.urlopen(f"{url}{sep}token={token}", timeout=120,
                                                context=ctx) as r, open(part, "wb") as f:
                        while chunk := r.read(1 << 16):
                            f.write(chunk)
                    part.rename(target)
                    new += 1
                    print(f"  + {short}/{target.relative_to(out / short)}")
                except Exception as e:  # per-file failure: skip it and carry on
                    part.unlink(missing_ok=True)
                    failed += 1
                    print(f"  ! {name}: {e}")
    return new, skipped, failed


def run(args):
    ctx = _ssl_context()
    tpath = token_path()
    if args.command == "login":
        login(args.base_url, ctx, tpath)
        return
    token = read_token(tpath, LEGACY_TOKEN)
    if not token:
        sys.exit("No token found. Run this first: quadratlader login")

    uid = api(args.base_url, ctx, token, "core_webservice_get_site_info")["userid"]
    courses = api(args.base_url, ctx, token, "core_enrol_get_users_courses", userid=uid)
    if args.list:
        for c in courses:
            print(f"{c['id']:>6}  {c['shortname']}  {c.get('fullname', '')}")
        return
    courses, unmatched = select_courses(courses, args.courses)
    for w in unmatched:
        print(f"No enrolled course matches: {w}")

    new = skipped = failed = 0
    for course in courses:
        print(course["shortname"])
        try:
            n, s, f = download_course(args.base_url, ctx, token, course, args.out)
        except RuntimeError as e:  # e.g. no access to this course: try the next one
            print(f"  ! {e}")
            failed += 1
            continue
        new, skipped, failed = new + n, skipped + s, failed + f
    print(f"\nDone: {new} new, {skipped} skipped (already present), {failed} failed.")
    print(f"Folder: {args.out.resolve()}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows consoles: never crash on non-ASCII names
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(
        prog="quadratlader",
        description="Download the files of your Moodle courses "
                    "(unofficial, not a project of TH Mannheim).")
    p.add_argument("command", nargs="?", choices=["login", "download"], default="download",
                   help="login: get and store a token; download: fetch files (default)")
    p.add_argument("--base-url", default=BASE, help="Moodle address (default: %(default)s)")
    p.add_argument("--out", type=Path, default=Path("Moodle"),
                   help="target folder (default: ./Moodle)")
    p.add_argument("--courses", nargs="+", metavar="ID|NAME",
                   help="course IDs or parts of the short name (default: all enrolled)")
    p.add_argument("--list", action="store_true", help="only list enrolled courses")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = p.parse_args(argv)
    args.base_url = args.base_url.rstrip("/")
    if not args.base_url.startswith("https://"):
        p.error("--base-url must start with https://")
    try:
        run(args)
    except (RuntimeError, OSError, ValueError, http.client.HTTPException) as e:
        sys.exit(f"Error: {e}")  # OSError covers URLError/HTTPError


if __name__ == "__main__":
    main()
