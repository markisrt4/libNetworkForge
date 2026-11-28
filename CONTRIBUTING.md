# Development

Use the existing working branch. Keep changes focused and avoid hardware
dependencies in the standard unit test suite.

```bash
git fetch origin
git switch main
git pull --ff-only
bash ci/setup_quality_env.sh
source .venv-quality/bin/activate
ruff format --check .
ruff check .
python -m pytest
bash ci/dev_check.sh
```

Use ruff format and ruff check directly. The quality gate includes strict mypy,
documentation checks and tests. Use Ubuntu CI for automated tests; reserve
real NetworkManager, USB and routing tests for an isolated hardware target.

On Termux, use the same quality environment and capture diagnostics:

```bash
(
    set -o pipefail
    log=$(mktemp)
    bash ci/dev_check.sh 2>&1 | tee "$log"
    status=$?
    termux-clipboard-set < "$log"
    rm -f "$log"
    exit "$status"
)
```

Do not run the privileged Renegade installer on Android. Keep documentation
aligned with implemented capabilities and distinguish mocked tests from physical
validation. Never commit passwords or generated keyfiles.
