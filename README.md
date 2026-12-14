<p align="center">
  <img src="assets/banner.svg" alt="quadratlader: Your Moodle courses. Offline. In order." width="100%">
</p>

<p align="center">
  <a href="https://github.com/r00tnomade/quadratlader/actions/workflows/ci.yml"><img src="https://github.com/r00tnomade/quadratlader/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.9%2B-0000FF" alt="Python 3.9+">
  <img src="https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-0000FF" alt="Linux | macOS | Windows">
  <img src="https://img.shields.io/badge/license-MIT-0000FF" alt="MIT license">
</p>

**quadratlader** is a small command-line tool that downloads every file from your Moodle courses and sorts it by course and section. Run it again whenever you like: it only fetches what is new and never overwrites anything.

> [!NOTE]
> **Unofficial project.** quadratlader is a private project by students. It is not affiliated with, endorsed by, or reviewed by Technische Hochschule Mannheim. The university and its Moodle instance (moodle.hs-mannheim.de) are named only to describe compatibility. The name is a nod to Mannheim, the "city of squares" (*Quadratestadt*); *Lader* is German for "loader".

## Features

- Downloads files and folders from all courses you are enrolled in, or only from the ones you pick.
- Skips existing files and never overwrites. Interrupted downloads leave no half-written files behind.
- Saves to `<out>/<course>/<section>/<file>` with file names that are valid on Linux, macOS and Windows.
- Stores only a Moodle token, never your password, and sends it only to the Moodle host you chose.
- One file, Python standard library only. `certifi` is used if installed.
- Works with moodle.hs-mannheim.de by default and with any other Moodle instance via `--base-url` (HTTPS only).

## Installation

You need Python 3.9 or newer and a Moodle account.

**With pipx** (gives you a `quadratlader` command):

```sh
pipx install git+https://github.com/r00tnomade/quadratlader.git
```

**Without installing anything:** download [`quadratlader.py`](quadratlader.py) and run it with `python3 quadratlader.py` (Windows: `py quadratlader.py`). The examples below use the `quadratlader` command; substitute as needed.

## Usage

```sh
quadratlader login              # once: asks for username and password, stores a token
quadratlader --list             # show the courses you are enrolled in
quadratlader                    # download everything into ./Moodle
quadratlader --courses 3909 MA1 # only some courses, by ID or part of the short name
quadratlader --out ~/uni/Moodle # choose another folder
```

Example output:

```text
MA1
  + MA1/Week 1/Lecture notes.pdf

Done: 1 new, 12 skipped (already present), 0 failed.
Folder: /home/you/Moodle
```

| Option | Meaning |
|---|---|
| `login` / `download` | get and store a token / fetch files (default) |
| `--base-url URL` | Moodle address, default `https://moodle.hs-mannheim.de` |
| `--out DIR` | target folder, default `./Moodle` |
| `--courses ID\|NAME ...` | course IDs or parts of the short name, default all |
| `--list` | only list enrolled courses |
| `--version` | print the version |

Only files from *File* and *Folder* activities are downloaded. Moodle's privacy policy and imprint attachments are skipped.

## Your token

| OS | Location |
|---|---|
| Linux | `$XDG_CONFIG_HOME/quadratlader/token`, else `~/.config/quadratlader/token` |
| macOS | `~/Library/Application Support/quadratlader/token` |
| Windows | `%APPDATA%\quadratlader\token` |

Treat the token like a password: anyone who has it can read your Moodle data. On Linux and macOS the file is created with mode `600`. To log out, delete the file. Depending on your instance, you can also revoke the token in Moodle under *Preferences → Security keys*. For compatibility the tool also reads an older `~/.moodle_token` if one exists.

## Fair use

- Only download material from your own courses.
- Respect your instructors' copyright and your university's rules.
- Do not redistribute downloaded material or commit it to a repository. `Moodle/` is in `.gitignore` for that reason.

## Troubleshooting

**`CERTIFICATE_VERIFY_FAILED` on macOS with Python from python.org.** These installs ship without CA certificates. Run `Install Certificates.command` from `/Applications/Python 3.x/`, or `python3 -m pip install certifi`. Certificate verification is never turned off.

**`login failed: ...`** The message comes from Moodle. Check username, password and `--base-url`. The tool requests a token for the `moodle_mobile_app` service; instances that disable the mobile app cannot issue one.

**`connection to Moodle dropped repeatedly`** The server cut off its answer three times in a row. Wait a moment and run the tool again; finished files are skipped.

**`No enrolled course matches: ...`** Use `--list` to look up the ID or short name.

## Development

```sh
python3 -m unittest
```

CI runs the tests on Linux, macOS and Windows with Python 3.9 and 3.13.

## License

[MIT](LICENSE)
