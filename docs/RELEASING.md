# A public release

**Prepared, not done.** The repository is private, nothing is on PyPI, and a classifier in `pyproject.toml` makes PyPI refuse an upload.

## The owner decides

1. **Go public at all?** A public repository can be copied at once, and a PyPI version number can never be used again.
2. **The repository only, or also PyPI?** The repository alone is enough to show the work, and it can be installed from a tag. PyPI means that strangers depend on it.
3. **The name.** `https://pypi.org/pypi/trajcheck/json` returned 404 on 2027-01-01, so it seemed free. Nothing reserves it, and PyPI may still refuse a name. This was not a trademark search.
4. **Who answers issues and security reports,** and where. There is no `SECURITY.md` yet.
5. **Your name and GitHub account** are in the commits, `LICENSE` and the links. `docs/reports/` and `docs/DECISIONS.md` are working notes: keep or remove them. Removing them does not remove them from the history.
6. **The version:** stay at 0.x. The public API has had no outside user.

## Step 1: make the repository public

1. Scan the full history: `gitleaks git --redact .` and read `git log --format='%an %ae %cn %ce' | sort -u`.
2. Read README, `docs/` and `prior_art/` once as a stranger. Check the licences in [LICENSES.md](LICENSES.md).
3. Add `SECURITY.md`. Change "private" in the README status line, `docs/INSTALL.md`, and this file.
4. On GitHub: Settings, General, Danger Zone, Change visibility. Only the owner does this.
5. Turn on private vulnerability reporting, secret scanning with push protection, and a rule that protects `main` and `v*` tags.

## Step 2: publish on PyPI, if wanted

1. Remove `"Private :: Do Not Upload"` from `pyproject.toml`. Make the relative links in the README absolute, since PyPI does not resolve them.
2. On PyPI, with two-factor login, add a **pending trusted publisher**: project `trajcheck`, owner `Dineshsoni02`, repository `trajcheck`, workflow `release.yml`, environment `pypi`. No token is stored anywhere. Do the same on TestPyPI.
3. On GitHub, create the environment `pypi` with the owner as required reviewer.
4. Write `.github/workflows/release.yml`, run by a `v*` tag, with `id-token: write` in the publishing job only. It runs the tests, `uv build --no-sources`, and `uv publish`. Pin all actions to commit SHAs. It does not exist yet, so that no tag can publish by accident.
5. Release to TestPyPI first. Install that version in an empty project and run the README example.
6. Raise the version, tag it, approve the environment, and install from PyPI to check.

If a release is bad, yank it on PyPI and publish a higher version. Deleting it does not free the number.

Sources: [uv, publishing](https://docs.astral.sh/uv/guides/package/), [PyPI, pending publishers](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).
