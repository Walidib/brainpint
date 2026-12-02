Closes #

## What changed

<!-- One or two sentences on what this pull request does and why. -->

## How to test

<!-- Steps or commands a reviewer can run to see it working. -->

## Checklist

- [ ] Title starts with the task ID, for example `BP-001 Project setup`
- [ ] `uv run pre-commit run --all-files` passes (ruff, mypy --strict, gitleaks)
- [ ] `uv run pytest --cov` passes, with tests added or updated for this change
- [ ] Database migration added, if models changed
- [ ] Decision record added in `docs/adr/`, if this makes a significant choice
- [ ] README or docs updated, if behaviour or setup changed
- [ ] No secrets, real personal data or employer code in the diff
