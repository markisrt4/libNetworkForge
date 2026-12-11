#!/usr/bin/env bash
# Run safe local Impact VPN checks before provisioning quality tools.
set -euo pipefail
cd "$(dirname -- "${BASH_SOURCE[0]}")/.."

mode="${1:-smoke}"
if [[ "$#" -gt 1 || ( "$mode" != smoke && "$mode" != full ) ]]; then
    echo "Usage: bash ci/test_impact_vpn.sh [smoke|full]" >&2
    exit 2
fi

node_ready=false
if command -v node >/dev/null &&
    node -e 'process.exit(Number(process.versions.node.split(".")[0]) < 18 ? 1 : 0)'; then
    node_ready=true
fi

if [[ "$mode" == full ]]; then
    missing=false
    if [[ ! -x .venv-quality/bin/forge-ci || ! -x .venv-quality/bin/python ]]; then
        echo 'Forge quality environment missing. Run bash ci/setup_quality_env.sh on a connected host.' >&2
        missing=true
    else
        required_forge="$(bash scripts/install_forge_ci.sh --version)"
        if ! installed_forge="$(.venv-quality/bin/python -I -c \
            'from importlib.metadata import version; print(version("forge-ci"))' 2>/dev/null)"; then
            echo 'Cannot read the Forge CI version from .venv-quality.' >&2
            missing=true
        elif [[ "$installed_forge" != "$required_forge" ]]; then
            printf 'Forge CI version mismatch: found %s, this branch requires %s.\n' \
                "$installed_forge" "$required_forge" >&2
            missing=true
        fi
        if [[ "$missing" == true ]]; then
            echo 'Refresh this branch’s environment with bash ci/setup_quality_env.sh.' >&2
        fi
    fi
    if [[ "$node_ready" == false ]]; then
        echo 'Full validation requires Node.js 18 or newer.' >&2
        missing=true
    fi
    if [[ "$missing" == true ]]; then
        echo 'Run smoke mode now for download-free Python and portal checks.' >&2
        exit 2
    fi
    source .venv-quality/bin/activate
fi

if ! command -v python3 >/dev/null ||
    ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
    echo 'Impact VPN tests require Python 3.11 or newer.' >&2
    exit 2
fi

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -p 'test_impact*.py' -v
bash -n products/impact-vpn/deployment/deploy-portal.sh
bash products/impact-vpn/deployment/deploy-portal.sh plan

if [[ "$node_ready" == true ]]; then
    for script in products/impact-vpn/web/*.js; do
        node --check "$script"
    done
    node --test tests/test_impact_dashboard.cjs
else
    echo 'SKIPPED: JavaScript syntax and dashboard tests require Node.js 18 or newer.' >&2
fi

if [[ "$mode" == full ]]; then
    for gate in check types docs size test build; do
        .venv-quality/bin/forge-ci "$gate"
    done
fi
