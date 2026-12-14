#!/usr/bin/env python3
"""quadratlader: laedt Dateien aus Moodle-Kursen ueber die Webservice-API.

Inoffizielles Hilfstool, kein offizielles Projekt der TH Mannheim.
Vorhandene Dateien werden uebersprungen, nie ueberschrieben.
Ablage: <out>/<Kurs-Kurzname>/<Abschnitt>/<Datei>

    quadratlader.py login                 # einmalig, speichert nur das Token
    quadratlader.py --list                # eingeschriebene Kurse anzeigen
    quadratlader.py --courses MA1 3909    # nur diese Kurse (ID oder Namensteil)
    quadratlader.py                       # alle Kurse laden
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

BASE = "https://moodle.hs-mannheim.de"
LEGACY_TOKEN = Path.home() / ".moodle_token"
SKIP = re.compile(r"Datenschutz|Impressum", re.I)
_BAD_CHARS = re.compile(r'[\x00-\x1f\\/:*?"<>|]+')
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$", re.I)


def token_path(system=None, env=None, home=None):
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
        os.chmod(path, 0o600)  # eine schon vorhandene Datei behaelt sonst ihre alten Rechte
    except OSError:
        pass  # Dateisysteme ohne POSIX-Rechte


def safe_name(name, limit=120):
    """Dateiname, der auf Windows, macOS und Linux gueltig ist."""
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
    """Gibt (Treffer, Auswahlbegriffe ohne Treffer) zurueck; ohne wanted alle Kurse."""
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
    # Zertifikatspruefung bleibt immer an; nur die Quelle der CA-Zertifikate wechselt.
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        pass
    # python.org-Installationen auf macOS bringen keine CA-Zertifikate mit.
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
            if i == attempts - 1:  # abgebrochene Antwort: kurz warten, erneut versuchen
                raise RuntimeError("Verbindung zu Moodle mehrfach abgebrochen") from None
            time.sleep(2 * (i + 1))


def login(base, ctx, path):
    user = input("Moodle-Anmeldename: ").strip()
    pw = getpass.getpass("Kennwort (wird nicht angezeigt): ")
    res = post(f"{base}/login/token.php",
               {"username": user, "password": pw, "service": "moodle_mobile_app"}, ctx)
    if "token" not in res:
        raise RuntimeError(f"Anmeldung fehlgeschlagen: {res.get('error', 'unbekannte Antwort')}")
    save_token(path, res["token"])
    print(f"Token gespeichert in {path}")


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
        sec_name = section.get("name") or f"Abschnitt {section.get('section')}"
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
                if not url.startswith(base + "/"):  # Token nie an fremde Hosts schicken
                    failed += 1
                    print(f"  ! {name}: Datei-URL liegt nicht auf {base}")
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
                except Exception as e:  # Fehler pro Datei: auslassen, weitermachen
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
        sys.exit("Kein Token gefunden. Zuerst: quadratlader.py login")

    uid = api(args.base_url, ctx, token, "core_webservice_get_site_info")["userid"]
    courses = api(args.base_url, ctx, token, "core_enrol_get_users_courses", userid=uid)
    if args.list:
        for c in courses:
            print(f"{c['id']:>6}  {c['shortname']}  {c.get('fullname', '')}")
        return
    courses, unmatched = select_courses(courses, args.courses)
    for w in unmatched:
        print(f"Kein eingeschriebener Kurs passt zu: {w}")

    new = skipped = failed = 0
    for course in courses:
        print(course["shortname"])
        try:
            n, s, f = download_course(args.base_url, ctx, token, course, args.out)
        except RuntimeError as e:  # z. B. Kurs ohne Zugriff: naechsten Kurs versuchen
            print(f"  ! {e}")
            failed += 1
            continue
        new, skipped, failed = new + n, skipped + s, failed + f
    print(f"\nFertig: {new} neu, {skipped} uebersprungen (schon vorhanden), {failed} fehlgeschlagen.")
    print(f"Ordner: {args.out.resolve()}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):  # Windows-Konsolen: Umlaute nie zum Absturz machen
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(
        prog="quadratlader",
        description="Laedt Dateien aus Moodle-Kursen (inoffiziell, kein Projekt der TH Mannheim).")
    p.add_argument("command", nargs="?", choices=["login", "download"], default="download",
                   help="login: Token holen und speichern; download: Dateien laden (Standard)")
    p.add_argument("--base-url", default=BASE, help="Moodle-Adresse (Standard: %(default)s)")
    p.add_argument("--out", type=Path, default=Path("Moodle"),
                   help="Zielordner (Standard: ./Moodle)")
    p.add_argument("--courses", nargs="+", metavar="ID|NAME",
                   help="Kurs-IDs oder Teile des Kurznamens (Standard: alle eingeschriebenen)")
    p.add_argument("--list", action="store_true", help="nur eingeschriebene Kurse anzeigen")
    args = p.parse_args(argv)
    args.base_url = args.base_url.rstrip("/")
    if not args.base_url.startswith("https://"):
        p.error("--base-url muss mit https:// beginnen")
    try:
        run(args)
    except (RuntimeError, OSError, ValueError, http.client.HTTPException) as e:  # OSError umfasst URLError/HTTPError
        sys.exit(f"Fehler: {e}")


if __name__ == "__main__":
    main()
