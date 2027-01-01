# Installing trajcheck in another project

The repository is private and there is no package on PyPI. Install from the git tag.

## On your own machine

```bash
uv add --dev "trajcheck @ git+https://github.com/Dineshsoni02/trajcheck@v0.1.0"
```

Git needs to be logged in to GitHub with an account that can read this repository. If another account is active, set the right one for this command only:

```bash
GH_TOKEN="$(gh auth token --user Dineshsoni02)" \
GIT_CONFIG_COUNT=1 \
GIT_CONFIG_KEY_0=credential.https://github.com.helper \
GIT_CONFIG_VALUE_0='!gh auth git-credential' \
uv add --dev "trajcheck @ git+https://github.com/Dineshsoni02/trajcheck@v0.1.0"
```

`uv.lock` then holds the exact commit, so a moved tag cannot change what you get.

It needs Python 3.11 to 3.13, LangGraph 1.1.6 to 1.3.x and `langchain-core` 1.4.7 or newer.

## In the CI of another private repository

The `GITHUB_TOKEN` of a workflow can only read its own repository. So `uv sync` cannot fetch trajcheck until one of these is set up. **None of them exists yet. Each is a decision for the repository owner.**

| Option | For | Against |
|---|---|---|
| **Read-only deploy key** on trajcheck, private half stored as a secret in the other repository | Reads this one repository and nothing else. Does not expire | Needs an SSH key, and the dependency written with `ssh://` or a URL rewrite |
| Fine-grained personal access token, trajcheck only, "Contents: read" | Works with the `https://` line above | Tied to a person. Should be given an end date, and then it breaks |
| Commit a built wheel into the other repository | No secret at all | Must be replaced by hand for each version |

My suggestion is the deploy key. Pull requests from forks get no secrets, so their CI would fail at this step. That does not matter while the repositories are private.

With a token stored as the secret `TRAJCHECK_READ_TOKEN`, these are the steps from [uv's documentation](https://docs.astral.sh/uv/guides/integration/github/#private-repos):

```yaml
- run: echo "${{ secrets.TRAJCHECK_READ_TOKEN }}" | gh auth login --with-token
- run: gh auth setup-git
- run: uv sync --locked
```

These steps have not been run, because the token does not exist. The local commands above have been run.
