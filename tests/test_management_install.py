"""Exercise management transaction in a temporary replica with service doubles."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

PRODUCT = Path(__file__).resolve().parents[1] / "products/impact-vpn"


@pytest.fixture
def appliance(tmp_path):
    bash = shutil.which("bash")
    assert bash is not None, "Deployment tests require Bash"
    commands = tmp_path / "bin"
    commands.mkdir()
    for folder in (
        "etc/systemd/system",
        "etc/nginx/conf.d",
        "opt",
        "var/backups",
        "run/impact-radio",
    ):
        (tmp_path / folder).mkdir(parents=True)
    source = (PRODUCT / "deployment/management.sh").read_text()
    # Isolate all host paths and replace the hardware/certificate preflight only.
    start = source.index("    for cmd in gunicorn")
    end = source.index("fi\nbackup=", start)
    source = source[:start] + f'    cd "{PRODUCT}"\n' + source[end:]
    for prefix in ("/etc/", "/opt/", "/var/", "/run/"):
        source = source.replace(prefix, str(tmp_path) + prefix)
    source = (
        source.replace("$EUID", "0")
        .replace('$(stat -c %u "$app")', "0")
        .replace("[[ -S ", "[[ -f ")
    )
    (tmp_path / "run/impact-radio/control").touch()
    script = tmp_path / "management.sh"
    script.write_text(source)
    for name, body in {
        "sleep": "exit 0",
        "systemctl": 'if [[ -n $FAIL && $1 == "$FAIL" ]]; then exit 1; fi',
        "nginx": "exit 0",
        "curl": 'if [[ $* == *internet.html* ]]; then cp web/internet.html "${!#}"; else echo 401; fi',
    }.items():
        cmd = commands / name
        cmd.write_text(f"#!{bash}\n" + body + "\n")
        cmd.chmod(0o700)

    def invoke(action="install", fail="", host="device.example"):
        return subprocess.run(
            [bash, str(script), action, host, "/cert", "/key"],
            check=False,
            env={
                "PATH": os.pathsep.join((str(commands), os.environ["PATH"])),
                "IMPACT_LAN_REVIEWED": "yes",
                "FAIL": fail,
            },
        ).returncode

    return invoke


@pytest.mark.parametrize("failure", ["reload", "enable"])
def test_transaction(appliance, tmp_path, failure):
    site = tmp_path / "etc/nginx/conf.d/impact-management.conf"
    assert appliance() == 0
    assert appliance() == 0
    for asset in (
        "status.js",
        "session.js",
        "internet.js",
        "internet.html",
        "networkforge-client.js",
        "internet-api.js",
    ):
        assert (tmp_path / "opt/impact-management/web" / asset).read_bytes() == (
            PRODUCT / "web" / asset
        ).read_bytes()
    original = site.read_bytes()
    assert appliance(fail=failure, host="changed.example") != 0
    assert site.read_bytes() == original
    assert appliance("remove") == 0
    assert not site.exists()
    assert appliance("remove") == 0


def test_preserve_external_tls(appliance, tmp_path):
    site = tmp_path / "etc/nginx/conf.d/impact-management.conf"
    site.write_text("existing deployment")
    assert appliance() != 0
    assert site.read_text() == "existing deployment"
