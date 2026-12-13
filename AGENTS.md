# Repository instructions

## Track every development branch in Linear

- Every feature, fix, or other task-specific development branch must have a
  corresponding Linear issue in the appropriate project. Search for an existing
  issue first; create one if none exists and the task scope is clear.
- Before creating an approved branch or starting work on an existing branch,
  record the repository name, exact branch name, objective, and acceptance
  criteria in its Linear issue. Link the pull request when available.
- Maintain exactly one Linear task per task-specific development branch by
  default. Track additional work within that issue's checklist rather than
  creating separate tasks for the same branch. Any exception requires explicit
  user approval and a documented rationale in the affected Linear issues.
  Multiple branches may support one issue when their repository and branch
  references are explicitly recorded.
- Keep implementation progress, blockers, validation evidence, and branch
  retirement or merge status current at meaningful milestones. Mark Done only
  after verification and user approval.
- This tracking requirement does not authorize creating or switching branches.
  Obtain explicit user approval first. Long-lived default branches are not
  separate tasks; track substantive work on them in the relevant Linear issue.
- If Linear is unavailable, report the missing tracking information at handoff
  and reconcile it when access returns. Do not invent issue identifiers.

## Development workflow

- Prefer delivering code directly on the approved GitHub branch. When the
  maintainer authorizes publication, commit and push the changes to that branch
  after checking its workflow triggers. If publishing is blocked, report the
  specific blocker before asking the maintainer to transfer files.

- Continue on the established branch; obtain explicit approval before creating or switching to a new working branch.
- Use `ruff check`, `ruff format`, and `python -m pytest`. Preserve strict typing and documentation gates.
- Prefer GitHub Actions for automated validation; reserve hardware-dependent checks for local devices.
- Provide user-facing test commands with `git fetch origin`, `git switch <existing-branch>`, and `git pull --ff-only` before testing. Use Termux `$TMPDIR` for temporary diagnostics and display and copy output with `termux-clipboard-set`.
- Keep changes focused and distinguish actual validation from pending checks.

### Shared clipboard diagnostics

- Prefer the installed Forge CI v0.8.0 `forge-clipboard` command for cross-platform diagnostic copying. Do not duplicate clipboard backend detection in scripts.
- Display actual stdout and stderr, use a temporary file outside the home directory, and preserve the original command exit status independently of clipboard success.
- For USB-sensitive commands, copy only after the hardware command finishes. Use `termux-clipboard-set` as the Termux fallback when Forge CI is not installed.

### In-progress merge safety

- Before running or recommending `git switch`, check for an unfinished merge using `git rev-parse -q --verify MERGE_HEAD`. If a merge is in progress, do not switch branches or pull; remain on the current branch and inspect `git status`.
- This rule overrides the normal requirement to include `git switch` and `git pull --ff-only` before testing. Resolve and complete the existing merge first, or obtain explicit approval before aborting it. Never automatically reset, stash, or discard merge work to permit a branch switch.

## Python packaging standard

- Use setuptools with `setuptools.build_meta` and `setuptools>=77` in
  `pyproject.toml`. Do not introduce alternative build backends without approval.
- For libraries using a src layout, use setuptools package discovery scoped to
  the intended package. Preserve source distribution contents with MANIFEST.in.
- Validate wheel and source distribution contents and installation, including
  offline builds using the provisioned Forge CI environment.
