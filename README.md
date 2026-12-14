<p align="center">
  <img src="assets/banner.svg" alt="quadratlader: Your Moodle courses. Offline. In order." width="100%">
</p>

<p align="center">
  <a href="https://github.com/r00tnomade/quadratlader/actions/workflows/ci.yml"><img src="https://github.com/r00tnomade/quadratlader/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-0000FF" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-0000FF" alt="Linux | macOS | Windows">
  <img src="https://img.shields.io/badge/license-MIT-0000FF" alt="MIT license">
</p>

**quadratlader** keeps a local copy of all files from your Moodle courses, sorted by course and section. Type `quadratlader`, that's it: the first run logs you in and remembers where your files go, every later run fetches only what is new. Nothing is ever overwritten.

> [!NOTE]
> **Unofficial project.** quadratlader is a private project by students. It is not affiliated with, endorsed by, or reviewed by Technische Hochschule Mannheim. The university and its Moodle instance (moodle.hs-mannheim.de) are named only to describe compatibility. The name is a nod to Mannheim, the "city of squares" (*Quadratestadt*); *Lader* is German for "loader".

## Features

- **One command.** No setup step: the first run asks for your Moodle login, and if your session expires it simply asks again.
- **Remembers your folder.** Choose it once with `--out`; after that `quadratlader` works from any directory.
- **Never overwrites.** When a file changes in Moodle, the new version is saved next to the old one as `Script (updated 2026-12-20).pdf`.
- **Fast.** Four downloads in parallel, automatic retries when the connection drops, no half-written files after an interruption.
- **Tidy.** `<folder>/<course>/<section>/<file>`, with file names that are valid on Linux, macOS and Windows.
- **Safe.** Stores only a Moodle token, never your password, and sends it only to your Moodle host.
- **No dependencies.** One file, Python standard library only (`certifi` is used if installed). Works with moodle.hs-mannheim.de by default and with other Moodle instances via `--base-url`.

## Installation

You need Python 3.9 or newer and a Moodle account.

**With pipx** (gives you a `quadratlader` command):

```sh
pipx install git+https://github.com/r00tnomade/quadratlader.git
```

**Without installing anything:** download [`quadratlader.py`](quadratlader.py) and run it with `python3 quadratlader.py` (Windows: `py quadratlader.py`). The examples below use the `quadratlader` command; substitute as needed.

## Usage

```sh
quadratlader                      # sync all your courses (logs you in on the first run)
quadratlader --out ~/uni/Moodle   # same, into another folder; remembered for next time
quadratlader --courses MA1 3909   # only some courses, by part of the short name or ID
quadratlader --list               # show the courses you are enrolled in
quadratlader logout               # forget the stored token
```

First run:

```text
Log in to https://moodle.hs-mannheim.de (your password is not stored, only a token).
Moodle username: jdoe
Password (hidden):
Logged in.

Syncing 6 course(s) into /home/you/Moodle
Fetching 184 file(s) ...
  + MA1/Week 1/Lecture notes.pdf
  ...
Done: 184 new, 0 updated, 0 unchanged, 0 failed.
```

Every run after that:

```text
Syncing 6 course(s) into /home/you/Moodle
Everything is up to date (184 files).
```

| Command / option | Meaning |
|---|---|
| `sync` | fetch new and changed files (default, can be left out) |
| `login` | log in again, e.g. with another account |
| `logout` | delete the stored token |
| `--courses ID\|NAME ...` | only these courses, default all |
| `--out DIR` | target folder, remembered; default `./Moodle` on the first run |
| `--list` | only list enrolled courses |
| `--base-url URL` | Moodle address, remembered; default `https://moodle.hs-mannheim.de` |
| `--version` | print the version |

The exit code is `0` when everything worked and `1` if a file failed, so the tool can run from cron or Task Scheduler. Without a terminal it never asks for a password; it tells you to run `quadratlader login` instead.

Only files from *File* and *Folder* activities are downloaded. Moodle's privacy policy and imprint attachments are skipped.

## Your token and settings

Both live in one folder, `token` and `config.json` (target folder and Moodle address):

| OS | Location |
|---|---|
| Linux | `$XDG_CONFIG_HOME/quadratlader/`, else `~/.config/quadratlader/` |
| macOS | `~/Library/Application Support/quadratlader/` |
| Windows | `%APPDATA%\quadratlader\` |

Treat the token like a password: anyone who has it can read your Moodle data. On Linux and macOS the file is created with mode `600`. `quadratlader logout` deletes it. Depending on your instance, you can also revoke the token in Moodle under *Preferences → Security keys*. For compatibility the tool also reads an older `~/.moodle_token` if one exists.

## Fair use

- Only download material from your own courses.
- Respect your instructors' copyright and your university's rules.
- Do not redistribute downloaded material or commit it to a repository. `Moodle/` is in `.gitignore` for that reason.

## Troubleshooting

**`CERTIFICATE_VERIFY_FAILED` on macOS with Python from python.org.** These installs ship without CA certificates. Run `Install Certificates.command` from `/Applications/Python 3.x/`, or `python3 -m pip install certifi`. Certificate verification is never turned off.

**`login failed: ...`** The message comes from Moodle. Check username, password and `--base-url`. The tool requests a token for the `moodle_mobile_app` service; instances that disable the mobile app cannot issue one.

**`connection to Moodle dropped repeatedly`** The server cut off its answer three times in a row. Wait a moment and run the tool again; finished files are skipped.

**Interrupted with Ctrl+C?** Finished files are kept and nothing is half-written. Run `quadratlader` again to continue.

**`No enrolled course matches: ...`** Use `--list` to look up the ID or short name.

## Development

```sh
python3 -m unittest
```

CI runs the tests on every push on Linux, macOS and Windows with Python 3.9 and 3.13. They include a full sync against a local fake Moodle server, so no real account is needed.

## License

[MIT](LICENSE)
