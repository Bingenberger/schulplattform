"""Production configuration, Caddy generation and stack rendering without Docker."""
import copy
import json
from pathlib import Path

import pytest
import yaml

from schulplattform import config as cfg
from schulplattform.catalogue import APPS, APP_IDS, RELEASE_IMAGES
from schulplattform.proxy import production_caddyfile
from schulplattform.stack import Layout, Stack, host_address, subnet

DIGEST = "@sha256:" + "a" * 64


def sample(**changes):
    data = {"schema": 1,
            "platform": {"management_domain": "verwaltung.schule.example", "acme_email": "it@schule.example",
                         "acme_environment": "production", "public_ipv4": "80.67.169.12"},
            "smtp": {"mode": "relay", "host": "smtp.provider.example", "port": 587, "security": "starttls",
                     "username": "schule", "sender": "noreply@schule.example", "sender_name": "Grundschule"},
            "backup": {"schedule": "02:30", "retention_days": 14},
            "apps": {app: {"enabled": True, "hostname": f"{app}.schule.example"} for app in APP_IDS}}
    for path, value in changes.items():
        target = data
        keys = path.split(".")
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value
    return data


class FakeRelease:
    version = "0.0.1"

    def image(self, name):
        return f"ghcr.io/bingenberger/{name}:0.0.1{DIGEST}"

    def install_compose(self, app_id, target):
        target.mkdir(parents=True, exist_ok=True)
        (target / "docker-compose.yml").write_text("services: {app: {image: x}}\n")

    def all_images(self, apps, mail_mode):
        return []


def test_valid_configuration_roundtrip(tmp_path):
    data = sample()
    path = tmp_path / "platform.toml"
    cfg.write(data, path)
    assert cfg.load(path) == data
    assert cfg.enabled_apps(data) == APP_IDS


@pytest.mark.parametrize("change,message", [
    ({"apps.gswb.hostname": "schulwissen.schule.example"}, "used twice"),
    ({"apps.gswb.hostname": "verwaltung.schule.example"}, "used twice"),
    ({"platform.public_ipv4": "10.0.0.5"}, "public address"),
    ({"platform.acme_environment": "custom"}, "acme_ca"),
    ({"apps.gswb.hostname": "Gross.Schule.example"}, "hostname"),
    ({"smtp": {"mode": "relay"}}, "required"),
])
def test_invalid_configuration_rejected(change, message):
    with pytest.raises(cfg.ConfigError, match=message):
        cfg.validate(sample(**change))


def test_custom_acme_allows_private_test_network():
    data = sample(**{"platform.acme_environment": "custom", "platform.public_ipv4": "10.0.2.15"})
    data["platform"]["acme_ca"] = "https://pebble.test:14000/dir"
    cfg.validate(data)


def test_configuration_file_must_not_be_world_writable(tmp_path):
    path = tmp_path / "platform.toml"
    cfg.write(sample(), path)
    path.chmod(0o666)
    with pytest.raises(cfg.ConfigError, match="writable"):
        cfg.load(path)


def test_production_caddyfile_uses_acme_and_strips_trust_headers():
    text = production_caddyfile([("wissen.schule.example", "schulwissen:8000"), ("rad.schule.example", None)],
                                ("verwaltung.schule.example", "dashboard:8000"), "it@schule.example", "production")
    assert "acme_ca https://acme-v02.api.letsencrypt.org/directory" in text
    assert "local_certs" not in text
    assert "request_header -X-Forwarded-*" in text and "request_header -Remote-User" in text
    assert 'respond "Wartung" 503' in text
    assert "reverse_proxy dashboard:8000" in text
    assert "/.well-known/schulplattform-check/" in text
    staging = production_caddyfile([], None, "it@schule.example", "staging")
    assert "acme-staging-v02" in staging


@pytest.mark.parametrize("args", [
    ([("a.example", "x:1")], None, "it@schule.example", "production"),          # invalid upstream port
    ([("a.example", "app:8000"), ("a.example", "app:8000")], None, "it@schule.example", "production"),
    ([], None, "not-an-email", "production"),
    ([], None, "it@schule.example", "custom"),                                   # custom without CA
])
def test_production_caddyfile_rejects_invalid_input(args):
    with pytest.raises(ValueError):
        production_caddyfile(*args)


def test_subnets_are_deterministic_and_disjoint():
    data = sample()
    nets = [subnet(data, APPS[a].index) for a in APP_IDS] + [subnet(data, 0)]
    assert len(set(nets)) == len(nets)
    assert host_address(data, APPS["gswb"].index, 2) == "10.231.1.2"


def render(tmp_path, data):
    layout = Layout(tmp_path / "root")
    stack = Stack(layout, data, FakeRelease())
    store = layout.secrets
    store.mkdir(parents=True, mode=0o700)
    (store / "smtp-password").write_text("x" * 40)
    (store / "smtp-password").chmod(0o600)
    domains = {app: data["apps"][app]["hostname"] for app in stack.apps}
    stack.render(domains)
    return layout, stack, domains


def test_render_overrides_use_configured_hostnames_and_fixed_proxy(tmp_path):
    data = sample()
    layout, stack, domains = render(tmp_path, data)
    for app in APP_IDS:
        override = yaml.load((layout.generated / f"{app}.yml").read_text(), Loader=_TagLoader)
        text = (layout.generated / f"{app}.yml").read_text()
        assert ".localhost" not in text and "local_certs" not in text, app
        assert f"sp-{app}-proxy" in text
        for service, image in APPS[app].images.items():
            assert override["services"][service]["image"].endswith(DIGEST)
        assert override["services"]["app"]["restart"] == "unless-stopped"
    helper = (layout.generated / "schulhelfer.yml").read_text()
    assert "BASE_URL: https://schulhelfer.schule.example" in helper
    assert "PROXY_IPS: 10.231.4.2" in helper and "SMTP_HOST: mailrelay" in helper
    env = (layout.runtime / "wissen.env").read_text()
    assert "SW_ALLOWED_HOSTS=schulwissen.schule.example,localhost" in env


def test_infrastructure_publishes_only_proxy_and_isolates_mail(tmp_path):
    layout, stack, _ = render(tmp_path, sample())
    infra = json.loads((layout.generated / "infra.yml").read_text())
    published = {name: svc.get("ports") for name, svc in infra["services"].items() if svc.get("ports")}
    assert published == {"proxy": ["80:80", "443:443"]}
    relay = infra["services"]["mailrelay"]
    assert set(relay["networks"]) == {"edge"} | {f"{a}-proxy" for a in APP_IDS if APPS[a].mail}
    assert {"schulwissen-proxy", "losverkauf-proxy", "schulanmeldung-proxy"} <= set(relay["networks"])
    assert "fundkiste-proxy" not in relay["networks"]          # apps without mail stay isolated
    assert "10.231.4.0/24" in relay["environment"]["RELAY_NETWORKS"]
    assert all(infra["networks"][f"{a}-proxy"]["internal"] for a in APP_IDS)
    assert "/var/run/docker.sock" not in json.dumps(infra)
    assert "smtp-password" in json.dumps(relay["volumes"])
    assert infra["services"]["dashboard"]["read_only"] is True
    assert infra["networks"]["gswb-proxy"]["ipam"]["config"][0] == {"subnet": "10.231.1.0/24",
                                                                    "ip_range": "10.231.1.128/25"}
    assert infra["services"]["proxy"]["networks"]["gswb-proxy"]["ipv4_address"] == "10.231.1.2"
    assert any(v.endswith(":/etc/caddy/conf:ro") for v in infra["services"]["proxy"]["volumes"])


def test_secret_projections_are_stable_and_never_overwritten(tmp_path):
    data = sample()
    layout, stack, domains = render(tmp_path, data)
    key = (layout.runtime / "gswb-key").read_text()
    assert len(key) >= 32 and oct((layout.runtime / "gswb-key").stat().st_mode)[-3:] == "444"
    assert (layout.runtime / "losverkauf/admin-hash").read_text() == ""
    stack.render(domains)  # idempotent
    assert (layout.runtime / "gswb-key").read_text() == key
    (layout.runtime / "gswb-key").chmod(0o644)
    (layout.runtime / "gswb-key").write_text("tampered" * 8)
    with pytest.raises(Exception, match="mismatch"):
        stack.render(domains)


def test_relay_requires_password_when_username_configured(tmp_path):
    layout = Layout(tmp_path / "root")
    stack = Stack(layout, sample(), FakeRelease())
    with pytest.raises(Exception, match="SMTP password"):
        stack.render({app: f"{app}.schule.example" for app in APP_IDS})


def test_only_dns_verified_hosts_are_routed(tmp_path):
    layout, stack, domains = render(tmp_path, sample())
    caddy = (layout.generated / "caddy" / "Caddyfile").read_text()
    assert "schule.example {" not in caddy  # nothing verified yet
    (layout.domains / "status.json").write_text(json.dumps({
        "gswb": {"hostname": domains["gswb"], "dns": "ok"},
        "abgen": {"hostname": domains["abgen"], "dns": "pending"}}))
    stack.write_caddyfile(domains, stack.routed(domains))
    caddy = (layout.generated / "caddy" / "Caddyfile").read_text()
    assert "gswb.schule.example {" in caddy and "abgen.schule.example {" not in caddy


class _TagLoader(yaml.SafeLoader):
    pass


_TagLoader.add_multi_constructor("!", lambda loader, suffix, node: (
    loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode) else
    loader.construct_mapping(node) if isinstance(node, yaml.MappingNode) else loader.construct_scalar(node)))


def test_release_images_cover_catalogue():
    for app, images in RELEASE_IMAGES.items():
        assert set(APPS[app].images.values()) <= {name for name, _ in images}


def test_router_uses_candidate_domains_during_transaction(tmp_path):
    from schulplattform.routing import Router
    layout, stack, domains = render(tmp_path, sample())
    (layout.domains / "current.json").write_text(json.dumps({"generation": "x", "domains": domains}))
    candidate = dict(domains, gswb="neu.schule.example")
    ok = lambda host: {"A": ["80.67.169.12"], "AAAA": []}
    router = Router(stack, None, resolve=ok, ask=None, domains=candidate)
    status = router.check_dns()
    assert status["gswb"]["hostname"] == "neu.schule.example" and status["gswb"]["dns"] == "ok"
    assert "gswb" in stack.routed(candidate)
    stack.write_caddyfile(candidate, stack.routed(candidate))
    assert "neu.schule.example {" in (layout.generated / "caddy" / "Caddyfile").read_text()


def test_kompetenz_worker_healthcheck_has_room_for_slow_vps(tmp_path):
    # Real VPS: the upstream check (full Flask import on 0.5 CPU) took ~5.7 s against a 5 s timeout.
    layout, _, _ = render(tmp_path, sample())
    override = yaml.load((layout.generated / "kompetenz-manager.yml").read_text(), Loader=_TagLoader)
    check = override["services"]["worker"]["healthcheck"]
    assert check["timeout"] == "30s" and check["start_period"] == "60s"


def test_resumed_apply_refreshes_overrides_before_starting_apps(tmp_path):
    from schulplattform.production import Platform
    layout, stack, domains = render(tmp_path, sample())
    stale = layout.generated / "kompetenz-manager.yml"
    stale.write_text("services: {}\n")
    platform = Platform.__new__(Platform)
    platform.stack = stack
    platform.current_domains = lambda: domains
    started = []
    stack.healthy = lambda app: app != "kompetenz-manager"
    stack.outdated = lambda app: False
    stack.migrate = lambda app: None
    stack.start = lambda app: started.append((app, "timeout: 30s" in stale.read_text()))
    platform.step_apps(None)
    assert ("kompetenz-manager", True) in started


def test_proxy_reloads_when_render_already_wrote_the_new_caddyfile(tmp_path):
    # Real server: 'apply --reconfigure' after switching to production wrote the Caddyfile in the
    # render step; the routes step saw no change and never reloaded Caddy, which kept staging.
    from schulplattform.routing import Router
    layout, stack, domains = render(tmp_path, sample())
    (layout.domains / "current.json").write_text(json.dumps({"generation": "x", "domains": domains}))
    stack.container = lambda project, service: {"Id": "proxy", "State": {"Running": True}}
    reloads = []
    stack.command = lambda argv, **kw: reloads.append(argv[4] if argv[1] == "exec" else argv[1])
    router = Router(stack, None, resolve=None, ask=None, domains=domains)
    router.apply_routes()                       # file already written by render(), CA not known: restart
    assert reloads == ["validate", "restart"]
    router.apply_routes()                       # loaded and unchanged: nothing
    assert reloads == ["validate", "restart"]
    stack.write_caddyfile(domains, {"gswb"})    # route change, same CA: reload is enough
    router.apply_routes()
    assert reloads[2:] == ["validate", "reload"]
    # Real server: staging -> production. A reload kept the staging certificates in Caddy's memory.
    stack.config = sample(**{"platform.acme_environment": "staging"})
    stack.write_caddyfile(domains, stack.routed(domains))
    router.apply_routes()
    assert reloads[4:] == ["validate", "restart"]


def test_kompetenz_fonts_directory_is_mounted_read_only_for_pdf_export(tmp_path):
    layout, _, _ = render(tmp_path, sample())
    override = yaml.load((layout.generated / "kompetenz-manager.yml").read_text(), Loader=_TagLoader)
    fonts = layout.runtime / "kompetenz-manager/fonts"
    assert fonts.is_dir()
    assert f"{fonts}:/usr/local/share/fonts:ro" in override["services"]["app"]["volumes"]


def test_fernet_secret_is_a_valid_key_and_stays_stable(tmp_path):
    from cryptography.fernet import Fernet
    layout, stack, _ = render(tmp_path, sample())
    projection = layout.runtime / "sl-journal/master-key"
    key = projection.read_text().strip()
    Fernet(key.encode())                                    # raises if the format is wrong
    stack.materialize_secrets()
    assert projection.read_text().strip() == key            # never regenerated
    assert (layout.secrets / "journal-master-key").read_text() == key


def test_upgrade_adds_new_apps_to_an_existing_installation(tmp_path):
    # 0.1.1 -> 0.2.0 on the real server: platform.toml and the domain store only know the ten
    # original apps; after 'configure' enables the new ones, 'apply --reconfigure' must add their
    # domain records, overrides and secrets without touching the existing ones.
    from schulplattform.production import Platform
    old_apps = APP_IDS[:10]
    new_apps = APP_IDS[10:]
    assert set(new_apps) == {"fundkiste", "schuleva", "schulkasse", "schulanmeldung", "sl-journal", "bildergalerie",
                             "grundschulbuch"}
    old = sample()
    old["apps"] = {app: old["apps"][app] for app in old_apps}
    path = tmp_path / "platform.toml"
    cfg.write(old, path)

    def platform_for(config):
        platform = Platform.__new__(Platform)
        platform.config = cfg.load(path) if config is None else config
        platform.layout = Layout(tmp_path / "root")
        platform.layout.prepare()
        platform.stack = Stack(platform.layout, platform.config, FakeRelease())
        platform._domains = None
        return platform

    before = platform_for(None)
    secret = lambda: (before.layout.runtime / "gswb-key").read_text()
    (before.layout.secrets / "smtp-password").write_text("x" * 40)
    (before.layout.secrets / "smtp-password").chmod(0o600)
    domains = before.current_domains()
    assert set(domains) == set(old_apps)
    before.stack.render(domains)
    gswb_key = secret()

    cfg.write(sample(), path)                      # what the wizard writes after 'configure'
    after = platform_for(None)
    domains = after.current_domains()
    assert set(domains) == set(APP_IDS)
    assert all(domains[app] == f"{app}.schule.example" for app in new_apps)
    after.stack.render(domains)
    for app in new_apps:
        assert (after.layout.generated / f"{app}.yml").is_file()
    assert secret() == gswb_key                    # existing secrets are kept
    stored = json.loads((after.layout.domains / "current.json").read_text())["domains"]
    assert set(stored) == set(APP_IDS)


def test_status_points_out_hostnames_changed_only_in_configure(tmp_path):
    # Real server: 'configure' set zackboing.gsndk.de, but the platform kept serving quiz.gsndk.de
    # without saying so; the change needs 'domain-change'.
    import types
    from schulplattform.installer import _domain_notes
    layout, stack, domains = render(tmp_path, sample(**{"apps.zackboing.hostname": "zackboing.schule.example"}))
    active = dict(domains, zackboing="quiz.schule.example")
    platform = types.SimpleNamespace(stack=stack, config=stack.config, layout=layout)
    notes = _domain_notes(platform, active)
    assert notes == ["Hinweis: zackboing läuft unter quiz.schule.example, platform.toml nennt "
                     "zackboing.schule.example. Umstellen mit: ./install.sh domain-change zackboing "
                     "zackboing.schule.example"]
    assert _domain_notes(platform, domains) == []
    (layout.domains / "pending.json").write_text(json.dumps({
        "status": "recovery-required", "old": {"domains": active}, "candidate": {"domains": domains}}))
    assert "nicht abgeschlossen" in _domain_notes(platform, domains)[0]


def test_apply_moves_a_healthy_app_to_its_new_release_image(tmp_path):
    # Real server (0.2.0 -> 0.2.1): losverkauf stayed on 0.1.0 because step_apps only restarted
    # unhealthy apps; the fixed image never ran.
    from schulplattform.production import Platform
    layout, stack, domains = render(tmp_path, sample())
    current = FakeRelease().image("losverkauf")
    old = "ghcr.io/bingenberger/losverkauf:0.1.0@sha256:" + "b" * 64
    def container(app, service):
        image = old if app == "losverkauf" else FakeRelease().image(APPS[app].images[service])
        return {"Config": {"Image": image}, "Image": "sha256:" + "c" * 64}
    stack.container = container
    stack.command = lambda argv, **kw: "[]"
    assert stack.outdated("losverkauf") and not stack.outdated("gswb")
    assert current.endswith("a" * 64)
    platform = Platform.__new__(Platform)
    platform.stack = stack
    platform.current_domains = lambda: domains
    stack.healthy = lambda app: True
    calls = []
    stack.migrate = lambda app: calls.append(("migrate", app))
    stack.start = lambda app: calls.append(("start", app))
    platform.step_apps(None)
    assert [c for c in calls if c[0] == "migrate"] == [("migrate", "losverkauf")]
    assert calls.index(("migrate", "losverkauf")) < calls.index(("start", "losverkauf"))
    assert platform.probe_apps(None) is False          # still the old container in this fake


def test_apply_recreates_a_healthy_app_after_a_config_change(tmp_path):
    # Real server: [apps.fahrradausbildung] karten = true reached the override, but the healthy
    # container on the current image was never started again and kept FP_KARTEN_KACHELN empty.
    from schulplattform.production import Platform
    config = sample()
    config["apps"]["fahrradausbildung"]["karten"] = True
    layout, stack, domains = render(tmp_path, config)
    assert "tile.openstreetmap.de" in (layout.generated / "fahrradausbildung.yml").read_text()
    platform = Platform.__new__(Platform)
    platform.stack = stack
    platform.current_domains = lambda: domains
    stack.healthy = lambda app: True
    stack.outdated = lambda app: False
    calls = []
    stack.migrate = lambda app: calls.append(("migrate", app))
    stack.start = lambda app: calls.append(("start", app))
    platform.step_apps(None)
    assert ("start", "fahrradausbildung") in calls
    assert not [c for c in calls if c[0] == "migrate"]   # same image: no migration


def test_confirmed_import_counts_as_first_access(tmp_path, monkeypatch, capsys):
    # Real server: status listed imported apps under "Erstzugang … offen" although their old
    # accounts had come along.
    import types
    from schulplattform import installer, importer, production
    state = tmp_path / "state"
    state.mkdir()
    (state / "bootstrap.json").write_text(json.dumps({"appSetup": {"zackboing": False, "gswb": False}}))
    fake = types.SimpleNamespace(layout=types.SimpleNamespace(state=state))
    monkeypatch.setattr(installer, "verify_bundle", lambda bundle, key: None)
    monkeypatch.setattr(production, "Platform", lambda *a, **kw: fake)
    monkeypatch.setattr(importer, "run_import", lambda platform, app, archive, confirm=False: {"mode": "x"})
    common = ["--bundle", str(tmp_path), "--trusted-key", str(tmp_path / "k")]
    installer._main(["import", "gswb", "a.tar.gpg", "--dry-run", *common])
    assert json.loads((state / "bootstrap.json").read_text())["appSetup"]["gswb"] is False
    installer._main(["import", "zackboing", "a.tar.gpg", "--confirm-replace", *common])
    assert json.loads((state / "bootstrap.json").read_text())["appSetup"] == {"zackboing": True, "gswb": False}


def test_nextcloud_index_runs_in_its_own_container(tmp_path, monkeypatch):
    # Real server: an OOM kill inside sp-schulwissen-app-1; the indexer shared the web workers'
    # memory limit via exec. It now gets a throwaway container of its own.
    import types
    from schulplattform import installer, production
    calls = []
    stack = types.SimpleNamespace(
        apps=("gswb", "schulwissen"),
        # Since schulwissen 0.2.0 the Betreuung may set up Nextcloud in the browser: no platform
        # files block needed, the app itself says "nichts zu tun".
        files_block=lambda app: "",
        service_state=lambda app, service: {"health": "healthy"},
        compose=lambda app, *args, **kw: calls.append((app, args)) or "",
    )
    fake = types.SimpleNamespace(stack=stack, layout=types.SimpleNamespace(state=tmp_path))
    monkeypatch.setattr(installer, "verify_bundle", lambda bundle, key: None)
    monkeypatch.setattr(production, "Platform", lambda *a, **kw: fake)
    installer._main(["nextcloud-index", "--quiet", "--bundle", str(tmp_path), "--trusted-key", str(tmp_path / "k")])
    [(app, args)] = calls
    assert app == "schulwissen" and args[:3] == ("run", "--rm", "--no-deps")
    assert "exec" not in args and args[-4:] == ("manage.py", "nextcloud_indexieren", "--anzahl", "50")


def test_schulwissen_indexes_only_from_the_platform_timer(tmp_path):
    layout, stack, domains = render(tmp_path, sample())
    override = yaml.load((layout.generated / "schulwissen.yml").read_text(), Loader=_TagLoader)
    assert override["services"]["app"]["environment"]["SW_HINTERGRUND"] == "false"


def _schulwissen_stack(tmp_path, old_tables):
    layout, stack, domains = render(tmp_path, sample())
    events = []

    def compose(app, *argv, **kw):
        events.append(("compose", app, argv))
        return f"{old_tables}\n" if "psql" in argv and "-tAc" in argv else ""
    stack.compose = compose
    stack.command = lambda argv, **kw: events.append(("command", tuple(argv))) or ""
    return layout, stack, domains, events


def test_schulwissen_migrate_refuses_the_old_database_with_a_hint(tmp_path):
    from schulplattform.state import StateError
    layout, stack, domains, events = _schulwissen_stack(tmp_path, 7)
    with pytest.raises(StateError, match="schulwissen-umstieg"):
        stack.migrate("schulwissen")
    assert not any("platform_migrate" in e[2] for e in events if e[0] == "compose")
    layout, stack, domains, events = _schulwissen_stack(tmp_path / "neu", 0)
    stack.migrate("schulwissen")
    assert ("compose", "schulwissen", ("run", "--rm", "--no-deps", "--pull", "never", "app", "python", "manage.py",
                                       "platform_migrate")) in events


def test_schulwissen_umstieg_asks_backs_up_then_empties(tmp_path, monkeypatch):
    import io
    from contextlib import nullcontext
    from types import SimpleNamespace
    from schulplattform import appsetup
    from schulplattform.state import StateError
    layout, stack, domains, events = _schulwissen_stack(tmp_path, 3)
    platform = SimpleNamespace(stack=stack, layout=layout)
    typed = []

    class Tty(io.StringIO):
        def write(self, text):
            return len(text)
    monkeypatch.setattr(appsetup, "open_tty", lambda: nullcontext(Tty(typed.pop(0))))
    backup = lambda app: events.append(("backup", app)) or {"archive": "schulwissen-x.spbk"}
    typed[:] = ["nein\n"]
    with pytest.raises(StateError, match="Abgebrochen"):
        appsetup.schulwissen_umstieg(platform, backup=backup)
    assert all(e[0] == "compose" and ("psql" in e[2] or e[2][0] == "up") for e in events)  # only looked
    events.clear()
    typed[:] = ["ja\n"]
    appsetup.schulwissen_umstieg(platform, backup=backup)
    kinds = [e[0] if e[0] != "compose" else e[2][0] for e in events]
    assert kinds.index("backup") < kinds.index("stop") < kinds.index("command")
    [wipe] = [e[1] for e in events if e[0] == "command"]
    assert "sp-schulwissen_medien:/medien" in wipe and wipe[-4:] == ("/medien", "-mindepth", "1", "-delete")
    drop = events[-1][2]
    assert "DROP DATABASE schulwissen WITH (FORCE)" in drop and "CREATE DATABASE schulwissen OWNER schulwissen" in drop
    # New schema already: nothing to ask, nothing deleted.
    layout, stack, domains, events = _schulwissen_stack(tmp_path / "neu", 0)
    appsetup.schulwissen_umstieg(SimpleNamespace(stack=stack, layout=layout), backup=backup)
    assert not any(e[0] in ("backup", "command") for e in events)
    stack.apps = tuple(a for a in stack.apps if a != "schulwissen")
    with pytest.raises(StateError, match="not installed"):
        appsetup.schulwissen_umstieg(SimpleNamespace(stack=stack, layout=layout), backup=backup)


def test_tafel_gallery_and_video_search_stay_off_until_configured(tmp_path):
    layout, stack, domains = render(tmp_path, sample(**{"apps.bildergalerie.enabled": False}))
    override = yaml.load((layout.generated / "grundschultafel.yml").read_text(), Loader=_TagLoader)
    app = override["services"]["app"]
    assert app["environment"]["GALLERY_ORIGIN"] == "" and app["environment"]["TAFEL_YOUTUBE_ENABLED"] == "0"
    key = layout.runtime / "tafel-youtube-key"
    assert key.read_text() == ""
    assert f"{key}:/run/secrets/youtube-key:ro" in app["volumes"]
    assert app["environment"]["YOUTUBE_API_KEY_FILE"] == "/run/secrets/youtube-key"
    # Other apps never see these settings.
    assert "GALLERY_ORIGIN" not in (layout.generated / "schulhelfer.yml").read_text()


def test_tafel_gallery_and_video_search_follow_configuration_and_key(tmp_path):
    data = sample(**{"apps.grundschultafel.gallery_origin": "https://pix.example.org"})
    cfg.validate(data)
    layout, stack, domains = render(tmp_path, data)
    from schulplattform.appsetup import _replace_projection
    _replace_projection(layout.runtime / "tafel-youtube-key", "AIza" + "x" * 35)
    stack.render(domains)                                   # 'empty' projection keeps the operator's key
    assert (layout.runtime / "tafel-youtube-key").read_text() == "AIza" + "x" * 35
    app = yaml.load((layout.generated / "grundschultafel.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    assert app["environment"]["GALLERY_ORIGIN"] == "https://pix.example.org"
    assert app["environment"]["TAFEL_YOUTUBE_ENABLED"] == "1"
    _replace_projection(layout.runtime / "tafel-youtube-key", "")
    stack.render(domains)
    app = yaml.load((layout.generated / "grundschultafel.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    assert app["environment"]["TAFEL_YOUTUBE_ENABLED"] == "0"


@pytest.mark.parametrize("app,origin,message", [
    ("grundschultafel", "http://pix.example.org", "gallery_origin"),
    ("grundschultafel", "https://pix.example.org/pfad", "gallery_origin"),
    ("gswb", "https://pix.example.org", "only supported"),
])
def test_gallery_origin_is_validated(app, origin, message):
    with pytest.raises(cfg.ConfigError, match=message):
        cfg.validate(sample(**{f"apps.{app}.gallery_origin": origin}))


def test_grundschulbuch_override_gallery_dictionary_assets_and_secret(tmp_path):
    layout, stack, domains = render(tmp_path, sample())
    override = yaml.load((layout.generated / "grundschulbuch.yml").read_text(), Loader=_TagLoader)
    app = override["services"]["app"]
    env = app["environment"]
    assert env["BASE_URL"] == "https://grundschulbuch.schule.example"
    # Own gallery with the shared token, own dictionary over its public origin.
    assert env["GALLERY_ORIGIN"] == "https://bildergalerie.schule.example"
    assert env["GALLERY_TOKEN_FILE"] == "/run/secrets/gallery-token"
    assert env["WOERTERBUCH_ORIGIN"] == "https://gswb.schule.example"
    token = layout.runtime / "gallery-api-token"
    assert f"{token}:/run/secrets/gallery-token:ro" in app["volumes"]
    assert app["ports"] == [] and set(override["networks"]) == {"proxy"}
    # Operator content directory exists (empty) and the compose file mounts it read-only via the variable.
    assert (layout.runtime / "grundschulbuch/inhalte").is_dir()
    env_vars = stack.environment()
    assert env_vars["GRUNDSCHULBUCH_ASSET_DIR"] == str(layout.runtime / "grundschulbuch/inhalte")
    assert env_vars["GRUNDSCHULBUCH_SECRET_FILE"] == str(layout.runtime / "buch-key")
    assert len((layout.runtime / "buch-key").read_text()) >= 32


def test_grundschulbuch_never_sends_the_token_to_a_foreign_gallery(tmp_path):
    data = sample(**{"apps.grundschulbuch.gallery_origin": "https://pix.example.org",
                     "apps.grundschulbuch.woerterbuch_origin": ""})
    cfg.validate(data)
    layout, _, _ = render(tmp_path, data)
    env = yaml.load((layout.generated / "grundschulbuch.yml").read_text(), Loader=_TagLoader)["services"]["app"]["environment"]
    assert env["GALLERY_ORIGIN"] == "https://pix.example.org" and env["GALLERY_TOKEN_FILE"] == ""
    assert env["WOERTERBUCH_ORIGIN"] == ""
    layout, _, _ = render(tmp_path / "off", sample(**{"apps.bildergalerie.enabled": False}))
    env = yaml.load((layout.generated / "grundschulbuch.yml").read_text(), Loader=_TagLoader)["services"]["app"]["environment"]
    assert env["GALLERY_ORIGIN"] == "" and env["GALLERY_TOKEN_FILE"] == ""


def test_abgen_uses_the_own_gallery_with_token_and_never_sends_it_elsewhere(tmp_path):
    layout, _, _ = render(tmp_path, sample())
    app = yaml.load((layout.generated / "abgen.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    assert app["environment"]["GALLERY_ORIGIN"] == "https://bildergalerie.schule.example"
    assert app["environment"]["GALLERY_TOKEN_FILE"] == "/run/secrets/gallery-token"
    assert f"{layout.runtime / 'gallery-api-token'}:/run/secrets/gallery-token:ro" in app["volumes"]
    data = sample(**{"apps.abgen.gallery_origin": "https://pix.example.org"})
    cfg.validate(data)
    layout, _, _ = render(tmp_path / "external", data)
    env = yaml.load((layout.generated / "abgen.yml").read_text(), Loader=_TagLoader)["services"]["app"]["environment"]
    assert env["GALLERY_ORIGIN"] == "https://pix.example.org" and env["GALLERY_TOKEN_FILE"] == ""
    layout, _, _ = render(tmp_path / "off", sample(**{"apps.bildergalerie.enabled": False}))
    env = yaml.load((layout.generated / "abgen.yml").read_text(), Loader=_TagLoader)["services"]["app"]["environment"]
    assert env["GALLERY_ORIGIN"] == "" and env["GALLERY_TOKEN_FILE"] == ""
    # The pdf service never gets the token.
    pdf = yaml.load((layout.generated / "abgen.yml").read_text(), Loader=_TagLoader)["services"]["pdf"]
    assert "GALLERY_TOKEN_FILE" not in pdf.get("environment", {}) and "volumes" not in pdf


def test_gallery_origin_survives_toml_roundtrip(tmp_path):
    data = sample(**{"apps.grundschultafel.gallery_origin": "https://pix.example.org"})
    path = tmp_path / "platform.toml"
    cfg.write(data, path)
    assert cfg.load(path)["apps"]["grundschultafel"]["gallery_origin"] == "https://pix.example.org"


def _tafel_env(tmp_path, data):
    layout, _, _ = render(tmp_path, data)
    override = yaml.load((layout.generated / "grundschultafel.yml").read_text(), Loader=_TagLoader)
    return override["services"]["app"]["environment"], layout


def test_tafel_uses_the_platforms_own_woerterbuch_by_default(tmp_path):
    env, layout = _tafel_env(tmp_path, sample())
    assert env["WOERTERBUCH_ORIGIN"] == "https://gswb.schule.example"
    assert "WOERTERBUCH_ORIGIN" not in (layout.generated / "gswb.yml").read_text()
    # No shared network: the board reaches gswb over its public origin only.
    networks = yaml.load((layout.generated / "grundschultafel.yml").read_text(), Loader=_TagLoader)["networks"]
    assert [n["name"] for n in networks.values()] == ["sp-grundschultafel-proxy"]


def test_woerterbuch_stays_off_without_gswb(tmp_path):
    env, _ = _tafel_env(tmp_path / "a", sample(**{"apps.gswb.enabled": False}))
    assert env["WOERTERBUCH_ORIGIN"] == ""


@pytest.mark.parametrize("value,expected", [("", ""), ("https://woerterbuch.example.org", "https://woerterbuch.example.org")])
def test_explicit_woerterbuch_origin_overrides_the_default(tmp_path, value, expected):
    data = sample(**{"apps.grundschultafel.woerterbuch_origin": value})
    cfg.validate(data)
    env, _ = _tafel_env(tmp_path, data)
    assert env["WOERTERBUCH_ORIGIN"] == expected
    path = tmp_path / "platform.toml"
    cfg.write(data, path)
    assert cfg.load(path)["apps"]["grundschultafel"]["woerterbuch_origin"] == value


@pytest.mark.parametrize("app,origin,message", [
    ("grundschultafel", "http://woerterbuch.example.org", "woerterbuch_origin"),
    ("grundschultafel", "https://woerterbuch.example.org/api", "woerterbuch_origin"),
    ("grundschultafel", "https://user@woerterbuch.example.org", "woerterbuch_origin"),
    ("schulhelfer", "https://woerterbuch.example.org", "only supported"),
])
def test_woerterbuch_origin_is_validated(app, origin, message):
    with pytest.raises(cfg.ConfigError, match=message):
        cfg.validate(sample(**{f"apps.{app}.woerterbuch_origin": origin}))


def _run_wizard(tmp_path, existing, answers):
    import os, pty, threading
    master, slave = pty.openpty()
    out = []
    reader = threading.Thread(target=lambda: _drain(master, out), daemon=True)
    reader.start()
    os.write(master, "".join(a + "\n" for a in answers).encode())
    try:
        return cfg.wizard(tmp_path / "platform.toml", existing, os.ttyname(slave))
    finally:
        os.close(slave)


def _drain(fd, out):
    import os
    try:
        while chunk := os.read(fd, 4096):
            out.append(chunk)
    except OSError:
        pass


@pytest.mark.parametrize("stored,typed,expected", [
    (None, "", None),                                         # default: own gswb
    ("", "", ""),                                             # "aus" is kept
    (None, "aus", ""),
    (None, "https://woerterbuch.example.org", "https://woerterbuch.example.org"),
])
def test_wizard_asks_for_the_woerterbuch(tmp_path, stored, typed, expected):
    existing = sample()
    if stored is not None:
        existing["apps"]["grundschultafel"]["woerterbuch_origin"] = stored
    # 6 platform questions, then per app: install + hostname (+ gallery, woerterbuch for board and book)
    answers = [""] * 6
    for app in APP_IDS:
        answers += ["", ""]
        if app == "bildergalerie":
            answers += [""]                         # publicly searchable?
        if app == "abgen":
            answers += [""]                         # gallery
        if app in ("grundschultafel", "grundschulbuch"):
            answers += ["", typed if app == "grundschultafel" else ""]
    answers += [""] * 12
    data = _run_wizard(tmp_path, existing, answers)
    assert data["apps"]["grundschultafel"].get("woerterbuch_origin") == expected


def test_tafel_uses_the_platforms_own_gallery_with_token(tmp_path):
    env, layout = _tafel_env(tmp_path, sample())
    assert env["GALLERY_ORIGIN"] == "https://bildergalerie.schule.example"
    assert env["GALLERY_TOKEN_FILE"] == "/run/secrets/gallery-token"
    tafel = yaml.load((layout.generated / "grundschultafel.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    gallery = yaml.load((layout.generated / "bildergalerie.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    token = layout.runtime / "gallery-api-token"
    assert f"{token}:/run/secrets/gallery-token:ro" in tafel["volumes"]
    assert f"{token}:/run/secrets/api-token:ro" in gallery["volumes"]
    assert len(token.read_text()) >= 32 and oct(token.stat().st_mode & 0o777) == "0o444"
    assert gallery["environment"]["GALLERY_PUBLIC"] == "true"
    assert gallery["environment"]["GALLERY_AI_KEY_FILE"] == ""                    # AI metadata off by default
    assert (layout.runtime / "gallery-ai-key").read_text() == ""
    networks = yaml.load((layout.generated / "bildergalerie.yml").read_text(), Loader=_TagLoader)["networks"]
    assert [n["name"] for n in networks.values()] == ["sp-bildergalerie-proxy"]


def test_external_gallery_never_receives_the_platform_token(tmp_path):
    env, _ = _tafel_env(tmp_path, sample(**{"apps.grundschultafel.gallery_origin": "https://pix.example.org"}))
    assert env["GALLERY_ORIGIN"] == "https://pix.example.org" and env["GALLERY_TOKEN_FILE"] == ""


def test_own_gallery_named_explicitly_still_gets_the_token(tmp_path):
    data = sample(**{"apps.grundschultafel.gallery_origin": "https://bildergalerie.schule.example"})
    env, _ = _tafel_env(tmp_path, data)
    assert env["GALLERY_TOKEN_FILE"] == "/run/secrets/gallery-token"


def test_gallery_can_be_switched_off_for_the_board(tmp_path):
    data = sample(**{"apps.grundschultafel.gallery_origin": ""})
    cfg.validate(data)
    env, _ = _tafel_env(tmp_path, data)
    assert env["GALLERY_ORIGIN"] == "" and env["GALLERY_TOKEN_FILE"] == ""


def test_private_gallery_and_dashboard_tile(tmp_path):
    data = sample(**{"apps.bildergalerie.public": False})
    cfg.validate(data)
    layout, _, _ = render(tmp_path, data)
    gallery = yaml.load((layout.generated / "bildergalerie.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    assert gallery["environment"]["GALLERY_PUBLIC"] == "false"
    with pytest.raises(cfg.ConfigError, match="only supported for bildergalerie"):
        cfg.validate(sample(**{"apps.gswb.public": True}))


def test_gallery_ai_key_switches_metadata_on(tmp_path):
    layout, stack, domains = render(tmp_path, sample())
    from schulplattform.appsetup import _replace_projection
    _replace_projection(layout.runtime / "gallery-ai-key", '{"type": "service_account", "project_id": "p"}')
    stack.render(domains)
    gallery = yaml.load((layout.generated / "bildergalerie.yml").read_text(), Loader=_TagLoader)["services"]["app"]
    assert gallery["environment"]["GALLERY_AI_KEY_FILE"] == "/run/secrets/ai-key"


def test_gallery_ai_key_command_checks_the_file(tmp_path):
    import json as _json
    from types import SimpleNamespace
    from schulplattform.appsetup import set_gallery_ai_key
    from schulplattform.state import StateError
    layout, stack, domains = render(tmp_path / "p", sample())
    calls = []
    stack.compose = lambda *argv, **kw: calls.append(argv)
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    bad = tmp_path / "bad.json"
    for content in ("kein json", _json.dumps({"type": "authorized_user"}), _json.dumps([1])):
        bad.write_text(content)
        with pytest.raises(StateError):
            set_gallery_ai_key(platform, bad)
    assert (layout.runtime / "gallery-ai-key").read_text() == "" and not calls
    good = tmp_path / "key.json"
    good.write_text(_json.dumps({"type": "service_account", "project_id": "p", "private_key": "-----BEGIN-----"}))
    assert set_gallery_ai_key(platform, good) is True
    assert _json.loads((layout.runtime / "gallery-ai-key").read_text())["project_id"] == "p"
    assert calls[-1][0] == "bildergalerie" and "--force-recreate" in calls[-1]
    assert set_gallery_ai_key(platform, None) is False
    assert (layout.runtime / "gallery-ai-key").read_text() == ""


def test_relative_paths_count_from_the_operators_directory(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from schulplattform import installer
    (tmp_path / "archiv.tar.gpg").write_bytes(b"x")
    monkeypatch.setenv("SP_CALLER_CWD", str(tmp_path))
    args = SimpleNamespace(action="import", target=["bildergalerie", "archiv.tar.gpg"], bundle=Path("releases/0.3.0"),
                           trusted_key=None, key_file=None, config=Path("/etc/schulplattform/platform.toml"))
    installer._resolve_caller_paths(args)
    assert args.target == ["bildergalerie", str(tmp_path / "archiv.tar.gpg")]
    assert args.bundle == Path("releases/0.3.0")          # not in the caller's directory: unchanged
    assert args.config == Path("/etc/schulplattform/platform.toml")


def _wissen_env(layout):
    lines = (layout.runtime / "wissen.env").read_text().splitlines()
    return dict(line.split("=", 1) for line in lines if line)


OIDC = {"apps.schulwissen.nextcloud_issuer": "https://cloud.schule.example",
        "apps.schulwissen.nextcloud_discovery_url": "https://cloud.schule.example/index.php/apps/oidc/openid-configuration",
        "apps.schulwissen.nextcloud_client_id": "AbC123xyz"}


def test_nextcloud_oidc_stays_off_until_the_secret_is_set(tmp_path):
    data = sample(**OIDC)
    cfg.validate(data)
    layout, stack, domains = render(tmp_path, data)
    assert (layout.runtime / "wissen-oidc").read_text() == ""
    assert not any(key.startswith("SW_OIDC") for key in _wissen_env(layout))   # empty _FILE would stop the app
    app = yaml.load((layout.generated / "schulwissen.yml").read_text(), Loader=_TagLoader)
    assert "oidc_client_secret" in app["services"]["app"]["secrets"]
    assert app["secrets"]["oidc_client_secret"]["file"] == str(layout.runtime / "wissen-oidc")
    from schulplattform.appsetup import _replace_projection
    _replace_projection(layout.runtime / "wissen-oidc", "geheim-123456")
    stack.render(domains)
    env = _wissen_env(layout)
    assert env["SW_OIDC_ISSUER"] == "https://cloud.schule.example"
    assert env["SW_OIDC_DISCOVERY_URL"].endswith("/apps/oidc/openid-configuration")
    assert env["SW_OIDC_CLIENT_ID"] == "AbC123xyz"
    assert env["SW_OIDC_CLIENT_SECRET_FILE"] == "/run/secrets/oidc_client_secret"
    assert "geheim" not in (layout.runtime / "wissen.env").read_text()


def test_nextcloud_oidc_without_toml_keys_ignores_the_secret(tmp_path):
    layout, stack, domains = render(tmp_path, sample())
    from schulplattform.appsetup import _replace_projection
    _replace_projection(layout.runtime / "wissen-oidc", "geheim-123456")
    stack.render(domains)
    assert not any(key.startswith("SW_OIDC") for key in _wissen_env(layout))


def test_nextcloud_oidc_config_is_checked():
    with pytest.raises(cfg.ConfigError, match="only supported for schulwissen"):
        cfg.validate(sample(**{"apps.gswb.nextcloud_issuer": "https://cloud.schule.example",
                               "apps.gswb.nextcloud_client_id": "x"}))
    with pytest.raises(cfg.ConfigError, match="belong together"):
        cfg.validate(sample(**{"apps.schulwissen.nextcloud_issuer": "https://cloud.schule.example"}))
    for bad in ("http://cloud.schule.example", "https://cloud.schule.example/a b", "https://x/\nSW_DEBUG=1", "https://cloud.schule.example\n"):
        with pytest.raises(cfg.ConfigError):
            cfg.validate(sample(**{**OIDC, "apps.schulwissen.nextcloud_issuer": bad}))
    with pytest.raises(cfg.ConfigError):
        cfg.validate(sample(**{**OIDC, "apps.schulwissen.nextcloud_client_id": "a\nSW_DEBUG=1"}))
    with pytest.raises(cfg.ConfigError, match="whitespace"):
        cfg.validate(sample(**{**OIDC, "apps.schulwissen.nextcloud_client_id": "abc\n"}))
    cfg.validate(sample(**{k: v for k, v in OIDC.items() if "discovery" not in k}))   # discovery is optional


def test_nextcloud_oidc_command(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from schulplattform import appsetup
    from schulplattform.state import StateError
    calls = []
    layout, stack, domains = render(tmp_path / "a", sample())
    stack.compose = lambda *argv, **kw: calls.append(argv)
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    monkeypatch.setattr(appsetup, "open_tty", lambda: nullcontext(None))
    answers = []
    monkeypatch.setattr(appsetup.getpass, "getpass", lambda *a, **kw: answers.pop(0))
    with pytest.raises(StateError, match="platform.toml"):
        appsetup.set_nextcloud_oidc(platform)                      # issuer/client id missing
    layout, stack, domains = render(tmp_path / "b", sample(**OIDC))
    stack.compose = lambda *argv, **kw: calls.append(argv)
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    answers[:] = ["kurz"]
    with pytest.raises(StateError):
        appsetup.set_nextcloud_oidc(platform)
    assert (layout.runtime / "wissen-oidc").read_text() == "" and not calls
    answers[:] = ["  geheim-123456  "]
    assert appsetup.set_nextcloud_oidc(platform) is True
    assert (layout.runtime / "wissen-oidc").read_text() == "geheim-123456"
    assert "SW_OIDC_CLIENT_SECRET_FILE" in _wissen_env(layout)
    assert calls[-1][0] == "schulwissen" and "--force-recreate" in calls[-1]
    answers[:] = [""]
    assert appsetup.set_nextcloud_oidc(platform) is False
    assert not any(key.startswith("SW_OIDC") for key in _wissen_env(layout))


def test_fahrrad_map_images_off_by_default_and_switchable(tmp_path):
    def kacheln(data):
        layout, _, _ = render(tmp_path / str(len(list(tmp_path.iterdir()))), data)
        doc = yaml.load((layout.generated / "fahrradausbildung.yml").read_text(), Loader=_TagLoader)
        return doc["services"]["app"]["environment"]["FP_KARTEN_KACHELN"]
    assert kacheln(sample()) == ""
    on = sample(**{"apps.fahrradausbildung.karten": True})
    cfg.validate(on)
    assert kacheln(on) == "https://tile.openstreetmap.de/{z}/{x}/{y}.png"
    assert kacheln(sample(**{"apps.fahrradausbildung.karten": False})) == ""
    with pytest.raises(cfg.ConfigError, match="only supported for fahrradausbildung"):
        cfg.validate(sample(**{"apps.gswb.karten": True}))


def test_wizard_keeps_hand_written_karten(tmp_path):
    existing = sample(**{"apps.fahrradausbildung.karten": True})
    answers = [""] * 6
    for app in APP_IDS:
        answers += ["", ""]
        if app == "bildergalerie":
            answers += [""]
        if app == "abgen":
            answers += [""]
        if app in ("grundschultafel", "grundschulbuch"):
            answers += ["", ""]
    answers += [""] * 12
    data = _run_wizard(tmp_path, existing, answers)
    assert data["apps"]["fahrradausbildung"]["karten"] is True


FILES = {"apps.schulwissen.nextcloud_files_url": "https://cloud.schule.example",
         "apps.schulwissen.nextcloud_files_user": "schulwissen"}


def test_nextcloud_files_stay_off_until_the_app_password_is_set(tmp_path):
    data = sample(**FILES)
    cfg.validate(data)
    layout, stack, domains = render(tmp_path, data)
    assert (layout.runtime / "wissen-nextcloud").read_text() == ""
    assert not any(key.startswith("SW_NEXTCLOUD") for key in _wissen_env(layout))
    app = yaml.load((layout.generated / "schulwissen.yml").read_text(), Loader=_TagLoader)
    assert "nextcloud_password" in app["services"]["app"]["secrets"]
    assert app["secrets"]["nextcloud_password"]["file"] == str(layout.runtime / "wissen-nextcloud")
    from schulplattform.appsetup import _replace_projection
    _replace_projection(layout.runtime / "wissen-nextcloud", "abcde-fghij-klmno")
    stack.render(domains)
    env = _wissen_env(layout)
    assert env["SW_NEXTCLOUD_URL"] == "https://cloud.schule.example"
    assert env["SW_NEXTCLOUD_NUTZER"] == "schulwissen"
    assert env["SW_NEXTCLOUD_PASSWORT_FILE"] == "/run/secrets/nextcloud_password"
    assert "abcde" not in (layout.runtime / "wissen.env").read_text()
    assert not any(key.startswith("SW_OIDC") for key in env)          # independent of the login


def test_nextcloud_files_config_is_checked():
    with pytest.raises(cfg.ConfigError, match="only supported for schulwissen"):
        cfg.validate(sample(**{"apps.gswb.nextcloud_files_url": "https://cloud.schule.example",
                               "apps.gswb.nextcloud_files_user": "x"}))
    with pytest.raises(cfg.ConfigError, match="belong together"):
        cfg.validate(sample(**{"apps.schulwissen.nextcloud_files_url": "https://cloud.schule.example"}))
    for key, bad in (("url", "http://cloud.schule.example"), ("url", "https://cloud.schule.example\n"),
                     ("user", "schul wissen"), ("user", "a\nSW_DEBUG=1"), ("user", "abc\n")):
        with pytest.raises(cfg.ConfigError):
            cfg.validate(sample(**{**FILES, f"apps.schulwissen.nextcloud_files_{key}": bad}))


def test_nextcloud_files_command(tmp_path, monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    from schulplattform import appsetup
    from schulplattform.state import StateError
    calls = []
    monkeypatch.setattr(appsetup, "open_tty", lambda: nullcontext(None))
    answers = []
    monkeypatch.setattr(appsetup.getpass, "getpass", lambda *a, **kw: answers.pop(0))
    layout, stack, domains = render(tmp_path / "a", sample())
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    with pytest.raises(StateError, match="platform.toml"):
        appsetup.set_nextcloud_files(platform)
    layout, stack, domains = render(tmp_path / "b", sample(**FILES))
    stack.compose = lambda *argv, **kw: calls.append(argv)
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    answers[:] = ["kurz"]
    with pytest.raises(StateError):
        appsetup.set_nextcloud_files(platform)
    assert (layout.runtime / "wissen-nextcloud").read_text() == "" and not calls
    answers[:] = ["  abcde-fghij-klmno  "]
    assert appsetup.set_nextcloud_files(platform) is True
    assert (layout.runtime / "wissen-nextcloud").read_text() == "abcde-fghij-klmno"
    assert "SW_NEXTCLOUD_PASSWORT_FILE" in _wissen_env(layout)
    assert calls[-1][0] == "schulwissen" and "--force-recreate" in calls[-1]
    answers[:] = [""]
    assert appsetup.set_nextcloud_files(platform) is False
    assert not any(key.startswith("SW_NEXTCLOUD") for key in _wissen_env(layout))


def test_app_reset_runs_the_shipped_script_in_the_running_app_with_the_typed_email(tmp_path, monkeypatch):
    import io
    from contextlib import nullcontext
    from types import SimpleNamespace
    from schulplattform import appsetup
    from schulplattform.state import StateError
    calls = []
    layout, stack, domains = render(tmp_path, sample())
    stack.compose = lambda *argv, **kw: calls.append((argv, kw))
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    typed = []
    class Tty(io.StringIO):
        def write(self, text):                                      # prompt goes to the screen, not the input
            return len(text)
    monkeypatch.setattr(appsetup, "open_tty", lambda: nullcontext(Tty(typed.pop(0))))
    assert "abgen" in stack.apps
    typed[:] = ["  Lehrerin@Schule.example \n"]
    appsetup.reset_app(platform, "abgen")
    (argv, kw), = calls
    script = (appsetup.RESET_DIR / "abgen.mjs").read_text()
    assert argv == ("abgen", "exec", "app", "node", "--input-type=module", "-e", script, "--", "lehrerin@schule.example")
    assert kw == {"tty": True, "capture": False}
    assert "/dev/tty" in script and "setPassword" in script and "deleteSessionsForUser" in script
    calls.clear(); typed[:] = ["\n"]
    appsetup.reset_app(platform, "abgen")                         # empty: list accounts only
    assert calls[0][0][-1] == "--"
    calls.clear(); typed[:] = ["kein-mail; rm -rf /\n"]
    with pytest.raises(StateError, match="Ungültige"):
        appsetup.reset_app(platform, "abgen")
    with pytest.raises(StateError, match="kein app-reset"):
        appsetup.reset_app(platform, "schulwissen")
    assert not calls
    stack.apps = tuple(a for a in stack.apps if a != "abgen")
    with pytest.raises(StateError, match="not installed"):
        appsetup.reset_app(platform, "abgen")


def test_gswb_rebuild_asks_backs_up_first_then_runs_the_shipped_script(tmp_path, monkeypatch):
    import io
    from contextlib import nullcontext
    from types import SimpleNamespace
    from schulplattform import appsetup
    from schulplattform.state import StateError
    events = []
    layout, stack, domains = render(tmp_path, sample())
    stack.compose = lambda *argv, **kw: events.append(("compose", argv, kw))
    stack.healthy = lambda app: True
    platform = SimpleNamespace(stack=stack, layout=layout, current_domains=lambda: domains)
    typed = []
    class Tty(io.StringIO):
        def write(self, text):
            return len(text)
    monkeypatch.setattr(appsetup, "open_tty", lambda: nullcontext(Tty(typed.pop(0))))
    backup = lambda app: events.append(("backup", app)) or {"archive": "gswb-x.tar.gpg"}
    typed[:] = ["nein\n"]
    with pytest.raises(StateError, match="Abgebrochen"):
        appsetup.rebuild_gswb_words(platform, backup=backup)
    assert not events
    typed[:] = [" Ja \n"]
    appsetup.rebuild_gswb_words(platform, backup=backup)
    script = (appsetup.RESET_DIR / "gswb_rebuild.py").read_text()
    assert events[0] == ("backup", "gswb")
    assert events[1][1] == ("gswb", "exec", "-T", "app", "python", "-c", script)
    assert events[1][2]["capture"] is False and events[1][2]["tty"] is True   # output reaches the operator
    assert "/app/seed/import_words" in script and "--rebuild" in script
    stack.healthy = lambda app: False
    with pytest.raises(StateError, match="nicht gesund"):
        appsetup.rebuild_gswb_words(platform, backup=backup)
    stack.apps = tuple(a for a in stack.apps if a != "gswb")
    with pytest.raises(StateError, match="not installed"):
        appsetup.rebuild_gswb_words(platform, backup=backup)


def test_every_app_reset_script_exists():
    from schulplattform import appsetup
    from schulplattform.catalogue import APPS
    for app in APPS.values():
        if app.reset:
            assert (appsetup.RESET_DIR / app.reset[1]).is_file(), app.id
