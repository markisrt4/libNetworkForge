"""Exercise GRUB protection helpers without touching host boot files."""

import subprocess
from pathlib import Path

import pytest

INSTALLER = Path(__file__).with_name("install-kernel.sh")
ENTRY = "menuentry 'Recovery' --id 'networkforge-r1' {\n    linux /r1/Image\n}\n"
OTHER = "menuentry 'Stock' --id 'stock' {\n    linux /stock/Image\n}\n"


@pytest.mark.parametrize(
    ("candidate", "expected"),
    [
        (OTHER + ENTRY, True),
        (OTHER, False),
        (ENTRY + ENTRY, False),
        (ENTRY.replace("/r1/Image", "/r2/Image"), False),
        (ENTRY.removesuffix("}\n"), False),
    ],
)
def test_named_default(tmp_path: Path, candidate: str, expected: bool) -> None:
    """Reject missing, duplicate, truncated or modified recovery entries."""
    original = tmp_path / "original.cfg"
    proposed = tmp_path / "candidate.cfg"
    original.write_text(OTHER + ENTRY)
    proposed.write_text(candidate)
    source = INSTALLER.read_text()
    helpers = source.split("named_entry() {", 1)[1].split("original_default=$(protected_entry", 1)[
        0
    ]
    comparison = source.split("preserves_default() {", 1)[1].split(
        '\nif [[ "$action" == remove ]]', 1
    )[0]
    script = (
        "set -euo pipefail\n"
        "effective_default=networkforge-r1\n"
        "named_entry() {"
        + helpers
        + 'original_default=$(protected_entry "$1")\n'
        + "preserves_default() {"
        + comparison
        + '\npreserves_default "$2"\n'
    )
    syntax = subprocess.run(
        ["bash", "-n", "-c", script],
        check=False,
        capture_output=True,
        text=True,
    )
    assert syntax.returncode == 0, syntax.stderr
    result = subprocess.run(
        ["bash", "-c", script, "test", str(original), str(proposed)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == (0 if expected else 1), result.stderr
