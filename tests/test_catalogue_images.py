"""Alle PostgreSQL-Datenbanken der Apps laufen mit dem zentral gepinnten Infrastruktur-Image."""
import json
from pathlib import Path

from schulplattform.catalogue import APPS

ROOT = Path(__file__).resolve().parents[1]


def engines():
    latest = max((p for p in (ROOT / "releases").iterdir() if p.is_dir()),
                 key=lambda p: [int(x) for x in p.name.split(".")])
    return {m["id"]: m["database"]["engine"] for m in
            (json.loads(f.read_text()) for f in (latest / "apps").glob("*.json"))}


def test_every_postgres_service_uses_the_catalogue_image():
    checked = []
    for app_id, engine in engines().items():
        if not engine.startswith("postgres"):
            continue
        app = APPS[app_id]
        assert app.database_services, app_id
        for service in app.database_services:
            assert f"\n  {service}:\n    image: {{{engine}}}\n" in app.override, (app_id, service)
            checked.append(app_id)
    assert {"abgen", "fahrradausbildung", "leseflux", "schulwissen"} <= set(checked)
