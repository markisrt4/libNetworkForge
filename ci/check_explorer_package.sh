#!/usr/bin/env bash
# Run in a provisioned Forge CI environment with the web extra and build.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
export PIP_NO_INDEX=1 PIP_NO_CACHE_DIR=1
python -m build --no-isolation --outdir "$out"
cd "$out"
for package in ./*.whl ./*.tar.gz; do
    target=$(mktemp -d "$out/target-XXXXXX")
    python -m pip install --no-deps --no-build-isolation --target "$target" "$package"
    PYTHONPATH="$target" "$target/bin/networkforge-discover" serve --help
    python -I -S - "$target" <<'PY'
import sys
sys.path.insert(0,sys.argv[1])
import networkforge.discovery as d
assert d.address_summary and 'fastapi' not in sys.modules
PY
    python -I - "$target" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
from fastapi.testclient import TestClient
from networkforge.explorer.api import ROOT, create_app
from networkforge.explorer.desktop import desktop_html
assert 'data-desktop="true"' in desktop_html()
assert '/assets/transport.js' not in desktop_html()
assert ROOT.is_relative_to(Path(sys.argv[1]))
with TestClient(create_app(),base_url="http://127.0.0.1:8080") as client:
    for path in ("/","/assets/app.js","/assets/transport.js","/assets/brand.css","/assets/style.css","/openapi.json","/api/v1/health"):
        assert client.get(path).status_code==200, path
PY
done
