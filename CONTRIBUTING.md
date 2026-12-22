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

The checked-in GitHub Actions workflow uses the shared Forge CI engine for
static checks, tests and distribution builds on Python 3.11, 3.12 and 3.13.
The engine version is pinned in `scripts/install_forge_ci.sh`. Setup defaults to
the public Forge CI distribution. Set `FORGE_CI_DIST_REPOSITORY` to use a
trusted compatible GitHub release mirror. An already provisioned environment
at the pinned version can run the local quality gate without refreshing the
Forge CI bootstrap.

Use `forge-ci docs` for Doxygen interface contracts, Markdown links and
Mermaid legends, `forge-ci size` for module size, and `forge-ci test` for
the hardware-independent suite. The shared engine provides these checks.

Use ruff format and ruff check directly. The quality gate includes strict mypy,
documentation checks and tests. Use Ubuntu CI for automated tests; reserve
real NetworkManager, USB and routing tests for an isolated hardware target.

On Termux, use the same command. Forge CI persists diagnostics and uses the
available clipboard backend on failure. Run
`bash ci/test_impact_vpn.sh smoke` for download-free product checks with
Python 3.11 or newer and Node.js 18 or newer.

Do not run the privileged Renegade installer on Android. Keep documentation
aligned with implemented capabilities and distinguish mocked tests from physical
validation. Never commit passwords or generated keyfiles.

The wheel installs the Python library and command-line tools. The Python
source distribution includes the fixtures and support scripts used by its
pytest suite. Use a Git checkout for appliance provisioning, portal assets,
kernel builds and hardware acceptance.

After provisioning and pushing the reviewed branch, use `ci/forge open-pr --draft`
to find an existing pull request or create a draft.
