"""Console-only first access per app (no default passwords, nothing over HTTP).

Uses the commands documented in each app's PLATFORM.md (catalogue.App.setup).
Values are read from the controlling terminal; passwords never appear as
arguments, in logs or in shell history.
"""
import getpass
import json
import os
import re
from pathlib import Path

from .catalogue import APPS
from .state import StateError
from .terminal import open_tty

PATTERNS = {"name": (r"[a-z][a-z0-9._-]{2,40}", "Persönlicher Benutzername"),
            "email": (r"[^@\s]{1,64}@[a-z0-9.-]{1,253}", "Persönliche E-Mail-Adresse"),
            "display": (r"[^\x00-\x1f<>\"]{2,80}", "Anzeigename")}


def _ask(tty, key):
    pattern, label = PATTERNS[key]
    for _ in range(3):
        tty.write(f"{label}: ")
        tty.flush()
        value = tty.readline().strip()
        if re.fullmatch(pattern, value):
            return value
        tty.write("  Ungültige Eingabe.\n")
    raise StateError("Abgebrochen")


def _write_projection(path, value):
    if path.is_symlink() or not path.exists():
        raise StateError("Projection missing; run apply first")
    if path.read_text():
        raise StateError(f"{path.name} ist bereits gesetzt; Änderung nur über eine ausdrückliche Rotation")
    temporary = path.with_name("." + path.name + ".new")
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444)
    with os.fdopen(fd, "w") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(temporary, 0o444)
    os.replace(temporary, path)


def setup_app(platform, app_id):
    if app_id not in platform.stack.apps:
        raise StateError("App is not installed")
    kind, spec, *rest = APPS[app_id].setup
    with open_tty() as tty:
        if kind == "host-hash":
            from werkzeug.security import generate_password_hash
            hash_file, *name_file = spec
            username = _ask(tty, "name")
            password = getpass.getpass("Passwort (mindestens 12 Zeichen, unsichtbar): ", stream=tty)
            again = getpass.getpass("Passwort wiederholen: ", stream=tty)
            if len(password) < 12 or password != again:
                raise StateError("Passwort zu kurz oder Wiederholung abweichend; nichts geändert")
            runtime = platform.layout.runtime
            if name_file:
                _write_projection(runtime / name_file[0], username)
            _write_projection(runtime / hash_file, generate_password_hash(password))
            platform.stack.render(platform.current_domains())
            platform.stack.compose(app_id, "up", "-d", "--pull", "never", "--no-build", "--force-recreate",
                                   "--wait", *APPS[app_id].services)
            tty.write(f"{app_id}: persönlicher Zugang '{username}' eingerichtet.\n")
            return
        values = {key: _ask(tty, key) for key in PATTERNS if any("{" + key + "}" in part for part in spec)}
    argv = [part.format(**values) for part in spec]
    if kind == "run":
        platform.stack.compose(app_id, "run", "--rm", "--no-deps", "--pull", "never", "app", *argv,
                               tty=True, capture=False)
    elif kind == "exec":
        platform.stack.compose(app_id, "exec", "app", *argv, tty=True, capture=False)
    else:
        raise StateError("Unknown setup kind")


RESET_DIR = Path(__file__).with_name("app_resets")


def reset_app(platform, app_id):
    """One-time password for a forgotten personal account; shown only on the terminal."""
    if app_id not in APPS or not APPS[app_id].reset:
        resettable = ", ".join(sorted(a for a, app in APPS.items() if app.reset))
        raise StateError(f"Für {app_id} gibt es kein app-reset (verfügbar: {resettable})")
    if app_id not in platform.stack.apps:
        raise StateError("App is not installed")
    interpreter, script = APPS[app_id].reset
    code = (RESET_DIR / script).read_text()
    with open_tty() as tty:
        tty.write("E-Mail-Adresse des Kontos (leer = nur Konten auflisten): ")
        tty.flush()
        email = tty.readline().strip()
    if email and not re.fullmatch(PATTERNS["email"][0], email.lower()):
        raise StateError("Ungültige E-Mail-Adresse; nichts geändert")
    argv = [*interpreter, "-e", code, "--", *([email.lower()] if email else [])]
    platform.stack.compose(app_id, "exec", "app", *argv, tty=True, capture=False)


def rebuild_gswb_words(platform, backup=None):
    """Rewrite the dictionary database from the word data shipped in the gswb image.

    Editorial changes made on the server (JSONs in the data volume) are replaced, so the
    operator confirms on the terminal and a backup of gswb is taken first. Teacher word
    lists and error reports stay."""
    if "gswb" not in platform.stack.apps:
        raise StateError("gswb is not installed")
    if not platform.stack.healthy("gswb"):
        raise StateError("gswb läuft nicht gesund; erst ./install.sh apply --reconfigure, nichts geändert")
    with open_tty() as tty:
        tty.write("Die Wörterdatenbank wird aus den Wortdaten des Images neu geschrieben.\n"
                  "Änderungen der Redaktion auf diesem Server gehen verloren; Wortlisten und\n"
                  "Fehlermeldungen bleiben. Vorher wird gswb gesichert. Fortfahren? (ja/nein): ")
        tty.flush()
        answer = tty.readline().strip().lower()
    if answer != "ja":
        raise StateError("Abgebrochen; nichts geändert")
    if backup is None:
        from .backups import BackupService
        backup = BackupService(platform).backup
    result = backup("gswb")
    print(f"Sicherung erstellt: {result['archive']}")
    code = (RESET_DIR / "gswb_rebuild.py").read_text()
    platform.stack.compose("gswb", "exec", "-T", "app", "python", "-c", code, tty=True, capture=False, timeout=1800)


def schulwissen_umstieg(platform, backup=None):
    """Switch schulwissen to the rebuilt 0.2.0: back up the old data, then empty database and attachments.

    Schulwissen 0.2.0 starts with an empty database and refuses the old schema (contents were test
    data only). Run once before (or after a refused) apply of the first release with 0.2.0; the
    backup belongs to the old version. Does nothing once the database has the new schema."""
    if "schulwissen" not in platform.stack.apps:
        raise StateError("schulwissen is not installed")
    stack = platform.stack
    if not stack.schulwissen_old_data():
        print("Schulwissen hat schon die Datenbank der neuen Version; nichts zu tun.")
        return
    with open_tty() as tty:
        tty.write("Schulwissen ab 0.2.0 beginnt mit einer leeren Datenbank. Alle Seiten, Konten und\n"
                  "Anhänge der alten Version werden gelöscht; vorher wird Schulwissen gesichert.\n"
                  "Fortfahren? (ja/nein): ")
        tty.flush()
        answer = tty.readline().strip().lower()
    if answer != "ja":
        raise StateError("Abgebrochen; nichts geändert")
    if backup is None:
        from .backups import BackupService
        backup = BackupService(platform).backup
    result = backup("schulwissen")
    print(f"Sicherung erstellt: {result['archive']} (passt nur zur alten Version)")
    stack.compose("schulwissen", "stop", "--timeout", "130", *reversed(APPS["schulwissen"].services))
    # Attachments first: should this fail, the old database is still there and the command can run again.
    from .backups import APP_UID, HELPER
    stack.command([stack.docker, "run", "--rm", "--network", "none", "--read-only", "--user", APP_UID,
                   "--cap-drop", "ALL", "--security-opt", "no-new-privileges:true",
                   "-v", "sp-schulwissen_medien:/medien", HELPER, "find", "/medien", "-mindepth", "1", "-delete"])
    stack.compose("schulwissen", "exec", "-T", "db", "psql", "-U", "postgres", "-d", "postgres",
                  "--set", "ON_ERROR_STOP=1", "-c", "DROP DATABASE schulwissen WITH (FORCE)",
                  "-c", "CREATE DATABASE schulwissen OWNER schulwissen")
    print("Schulwissen ist geleert. Jetzt ./install.sh apply … (mit dem Bundle der neuen Version), "
          "danach ./install.sh app-setup schulwissen für das erste Konto.")


YOUTUBE_KEY = "tafel-youtube-key"


def _replace_projection(path, value):
    """Rotatable operator key (unlike first-access hashes): replace atomically, empty disables."""
    if path.is_symlink() or not path.exists():
        raise StateError("Projection missing; run apply first")
    temporary = path.with_name("." + path.name + ".new")
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o444)
    with os.fdopen(fd, "w") as stream:
        stream.write(value)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(temporary, 0o444)
    os.replace(temporary, path)


def set_youtube_key(platform):
    """Store the YouTube Data API key for the grundschultafel video search; empty input switches it off."""
    if "grundschultafel" not in platform.stack.apps:
        raise StateError("grundschultafel is not installed")
    with open_tty() as tty:
        key = getpass.getpass("YouTube-API-Schlüssel (unsichtbar, leer = Videosuche aus): ", stream=tty).strip()
    if key and not re.fullmatch(r"[A-Za-z0-9_-]{20,100}", key):
        raise StateError("Das sieht nicht nach einem YouTube-API-Schlüssel aus; nichts geändert")
    _replace_projection(platform.layout.runtime / YOUTUBE_KEY, key)
    platform.stack.render(platform.current_domains())
    platform.stack.compose("grundschultafel", "up", "-d", "--pull", "never", "--no-build", "--force-recreate",
                           "--wait", *APPS["grundschultafel"].services)
    return bool(key)


GALLERY_AI_KEY = "gallery-ai-key"


def set_gallery_ai_key(platform, source):
    """Service-account JSON for the gallery's optional AI metadata (Gemini/Vertex AI); None switches it off.

    The key is read from a file the operator copied to the server (it is multi-line JSON, not typed
    in), checked for shape, stored as a read-only projection and the source should be deleted."""
    if "bildergalerie" not in platform.stack.apps:
        raise StateError("bildergalerie is not installed")
    value = ""
    if source is not None:
        if not source.is_file() or source.is_symlink() or source.stat().st_size > 16384:
            raise StateError(f"{source}: keine reguläre Datei (höchstens 16 KiB); nichts geändert")
        try:
            data = json.loads(source.read_text())
        except (ValueError, UnicodeDecodeError):
            raise StateError("Die Datei ist kein JSON; nichts geändert") from None
        if not isinstance(data, dict) or data.get("type") != "service_account" or not data.get("project_id") \
                or not data.get("private_key"):
            raise StateError("Das ist kein Google-Service-Account-Schlüssel; nichts geändert")
        value = json.dumps(data)
    _replace_projection(platform.layout.runtime / GALLERY_AI_KEY, value)
    platform.stack.render(platform.current_domains())
    platform.stack.compose("bildergalerie", "up", "-d", "--pull", "never", "--no-build", "--force-recreate",
                           "--wait", *APPS["bildergalerie"].services)
    return bool(value)


WISSEN_OIDC = "wissen-oidc"


def set_nextcloud_oidc(platform):
    """Client secret for schulwissen's Nextcloud login; empty input switches the login off.

    Issuer and client id come from platform.toml (apps.schulwissen.nextcloud_issuer /
    nextcloud_client_id); the secret is typed in invisibly and kept as a read-only projection."""
    if "schulwissen" not in platform.stack.apps:
        raise StateError("schulwissen is not installed")
    entry = platform.stack.config["apps"]["schulwissen"]
    if not (entry.get("nextcloud_issuer") and entry.get("nextcloud_client_id")):
        raise StateError("Zuerst nextcloud_issuer und nextcloud_client_id unter [apps.schulwissen] in "
                         "platform.toml eintragen; nichts geändert")
    with open_tty() as tty:
        secret = getpass.getpass("Client-Geheimnis aus Nextcloud (unsichtbar, leer = Nextcloud-Anmeldung aus): ",
                                 stream=tty).strip()
    if secret and not re.fullmatch(r"[\x21-\x7e]{8,500}", secret):
        raise StateError("Das sieht nicht nach einem Client-Geheimnis aus; nichts geändert")
    _replace_projection(platform.layout.runtime / WISSEN_OIDC, secret)
    platform.stack.render(platform.current_domains())
    platform.stack.compose("schulwissen", "up", "-d", "--pull", "never", "--no-build", "--force-recreate",
                           "--wait", *APPS["schulwissen"].services)
    return bool(secret)


WISSEN_NEXTCLOUD = "wissen-nextcloud"


def set_nextcloud_files(platform):
    """App password of schulwissen's technical Nextcloud account; empty input switches the file picker off.

    URL and user come from platform.toml (apps.schulwissen.nextcloud_files_url / nextcloud_files_user)."""
    if "schulwissen" not in platform.stack.apps:
        raise StateError("schulwissen is not installed")
    entry = platform.stack.config["apps"]["schulwissen"]
    if not (entry.get("nextcloud_files_url") and entry.get("nextcloud_files_user")):
        raise StateError("Zuerst nextcloud_files_url und nextcloud_files_user unter [apps.schulwissen] in "
                         "platform.toml eintragen; nichts geändert")
    with open_tty() as tty:
        secret = getpass.getpass(f"App-Passwort des Nextcloud-Kontos {entry['nextcloud_files_user']} "
                                 "(unsichtbar, leer = Dateiauswahl aus): ", stream=tty).strip()
    if secret and not re.fullmatch(r"[\x21-\x7e]{8,500}", secret):
        raise StateError("Das sieht nicht nach einem App-Passwort aus; nichts geändert")
    _replace_projection(platform.layout.runtime / WISSEN_NEXTCLOUD, secret)
    platform.stack.render(platform.current_domains())
    platform.stack.compose("schulwissen", "up", "-d", "--pull", "never", "--no-build", "--force-recreate",
                           "--wait", *APPS["schulwissen"].services)
    return bool(secret)
