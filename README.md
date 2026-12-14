<p align="center">
  <img src="assets/banner.svg" alt="quadratlader: Deine Moodle-Kurse. Offline. In Ordnung." width="100%">
</p>

# quadratlader

Kommandozeilentool, das Kursdateien aus Moodle über die Webservice-API herunterlädt und nach Kurs und Abschnitt sortiert ablegt.

> **Inoffizielles Projekt.** quadratlader ist ein privates Projekt von Studierenden. Es ist nicht mit der Technischen Hochschule Mannheim verbunden und wird von ihr weder unterstützt noch geprüft. Der Name der Hochschule und ihrer Moodle-Instanz (moodle.hs-mannheim.de) wird nur genannt, um zu beschreiben, womit das Tool kompatibel ist. Der Projektname spielt auf Mannheim als "Quadratestadt" an.

## Features

- Lädt Dateien und Ordner aus allen Kursen, in die du eingeschrieben bist, oder nur aus ausgewählten Kursen.
- Überspringt vorhandene Dateien und überschreibt nie etwas. Ein erneuter Lauf lädt nur Neues nach.
- Legt alles ab als `<Zielordner>/<Kurs-Kurzname>/<Abschnitt>/<Datei>`, mit Dateinamen, die auf Linux, macOS und Windows gültig sind.
- Speichert nur das Moodle-Token, nie dein Kennwort.
- Läuft auf Linux, macOS und Windows, nur mit der Python-Standardbibliothek (`certifi` ist optional).
- Funktioniert mit moodle.hs-mannheim.de und über `--base-url` mit anderen Moodle-Instanzen (`https://` ist Pflicht).

Es werden nur Dateien aus Aktivitäten vom Typ "Datei" und "Verzeichnis" geladen. Dateien, deren Name "Datenschutz" oder "Impressum" enthält, werden ausgelassen.

## Voraussetzungen

- Python 3.8 oder neuer (der Code nutzt den Walrus-Operator)
- Ein Moodle-Konto auf der gewünschten Instanz
- Optional: `certifi` für die CA-Zertifikate (siehe [Fehlerbehebung](#fehlerbehebung))

## Installation

Per Git:

```sh
git clone https://github.com/r00tnomade/quadratlader.git
cd quadratlader
```

Oder die Datei `quadratlader.py` einzeln herunterladen und in einen beliebigen Ordner legen. Eine weitere Installation ist nicht nötig.

## Nutzung

macOS und Linux verwenden `python3`, Windows verwendet den Launcher `py`. Die Beispiele unten zeigen `python3`; unter Windows ersetzt du `python3` durch `py`.

### 1. Anmelden (einmalig)

```sh
python3 quadratlader.py login
```

```powershell
py quadratlader.py login
```

Das Tool fragt Anmeldenamen und Kennwort ab (das Kennwort wird nicht angezeigt), holt ein Token und speichert nur dieses. Mit `--base-url` meldest du dich an einer anderen Moodle-Instanz an:

```sh
python3 quadratlader.py login --base-url https://moodle.example.org
```

### 2. Kurse anzeigen

```sh
python3 quadratlader.py --list
```

Ausgabe pro Kurs: ID, Kurzname, vollständiger Name.

### 3. Herunterladen

```sh
# alle eingeschriebenen Kurse nach ./Moodle
python3 quadratlader.py

# nur bestimmte Kurse, per ID oder Teil des Kurznamens
python3 quadratlader.py --courses 3909 MA1

# anderer Zielordner
python3 quadratlader.py --out ~/Studium/Moodle
```

Beispielausgabe:

```text
MA1
  + MA1/Woche 1/Skript.pdf

Fertig: 1 neu, 12 uebersprungen (schon vorhanden), 0 fehlgeschlagen.
Ordner: /home/du/Moodle
```

`download` ist der Standardbefehl und kann weggelassen werden.

### Optionen

| Option | Bedeutung |
|---|---|
| `login` / `download` | Token holen und speichern / Dateien laden (Standard) |
| `--base-url URL` | Moodle-Adresse, Standard `https://moodle.hs-mannheim.de` |
| `--out ORDNER` | Zielordner, Standard `./Moodle` |
| `--courses ID\|NAME ...` | Kurs-IDs oder Teile des Kurznamens, Standard: alle |
| `--list` | nur eingeschriebene Kurse anzeigen |

## Wo liegt das Token?

| System | Pfad |
|---|---|
| macOS | `~/Library/Application Support/quadratlader/token` |
| Linux | `$XDG_CONFIG_HOME/quadratlader/token`, sonst `~/.config/quadratlader/token` |
| Windows | `%APPDATA%\quadratlader\token` |

Zusätzlich liest das Tool als Rückfall eine ältere Datei `~/.moodle_token`, falls vorhanden.

**Behandle das Token wie ein Passwort.** Wer es hat, kann auf deine Moodle-Daten zugreifen. Die Datei wird unter macOS und Linux mit Rechten `600` angelegt. Abmelden heißt: Token-Datei löschen. Zusätzlich kannst du das Token in Moodle unter Profil → Sicherheitsschlüssel widerrufen, falls deine Instanz das anbietet.

Das Token wird nur an die angegebene Moodle-Adresse geschickt. Datei-URLs, die auf einen anderen Host zeigen, werden nicht geladen.

## Fair Use

- Lade nur Material aus deinen eigenen Kursen.
- Beachte das Urheberrecht der Lehrenden und die Regeln deiner Hochschule.
- Gib heruntergeladene Unterlagen nicht weiter und committe sie nicht in ein Repository. Der Ordner `Moodle/` steht deshalb in der `.gitignore`.

## Fehlerbehebung

**SSL-Fehler (`CERTIFICATE_VERIFY_FAILED`) mit Python von python.org auf macOS.** Diese Installationen bringen keine CA-Zertifikate mit. Führe entweder `Install Certificates.command` aus dem Ordner `/Applications/Python 3.x/` aus oder installiere `certifi`:

```sh
python3 -m pip install certifi
```

Das Tool nutzt `certifi`, sobald es installiert ist. Die Zertifikatsprüfung bleibt in jedem Fall eingeschaltet.

**`login` schlägt fehl.** Die Fehlermeldung kommt von Moodle ("Anmeldung fehlgeschlagen: ..."). Prüfe Anmeldename und Kennwort und ob `--base-url` zur richtigen Instanz passt. Das Tool fordert das Token für den Dienst `moodle_mobile_app` an; erlaubt eine Instanz das nicht, kann sie kein Token ausstellen.

**"Kein Token gefunden".** Führe zuerst `login` aus.

**"Kein eingeschriebener Kurs passt zu: ...".** Zeige mit `--list` die ID und den Kurznamen an und gib sie bei `--courses` an.

## Tests

```sh
python3 -m unittest
```

## Lizenz

[MIT](LICENSE), Copyright (c) 2026 quadratlader contributors.

## English summary

quadratlader is an unofficial command-line tool by students that downloads course files from Moodle through the Moodle web service API. It is not affiliated with, endorsed by, or reviewed by Technische Hochschule Mannheim; the university's name is used only to describe compatibility. The default instance is moodle.hs-mannheim.de; other instances work via `--base-url` (HTTPS only).

- Skips existing files and never overwrites. Stores only the token, not your password.
- Runs on Linux, macOS and Windows with the Python standard library only (`certifi` optional).
- Quick start: `python3 quadratlader.py login`, then `python3 quadratlader.py --list`, then `python3 quadratlader.py` (Windows: `py`).
- Treat the token like a password. To log out, delete the token file (paths above).
- Use it only for your own courses, respect instructors' copyright, and do not redistribute or commit downloaded material.
- Tests: `python3 -m unittest`. License: MIT.
