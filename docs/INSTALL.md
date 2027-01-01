# Installing trajcheck in another project

The repository is private and there is no package on PyPI. Use the git tag on your own machine, or commit a wheel, which also works in CI.

## On your own machine

```bash
uv add --dev "trajcheck @ git+https://github.com/Dineshsoni02/trajcheck@v0.1.1"
```

Git needs to be logged in to GitHub with an account that can read this repository. If another account is active, set the right one for this command only:

```bash
GH_TOKEN="$(gh auth token --user Dineshsoni02)" \
GIT_CONFIG_COUNT=1 \
GIT_CONFIG_KEY_0=credential.https://github.com.helper \
GIT_CONFIG_VALUE_0='!gh auth git-credential' \
uv add --dev "trajcheck @ git+https://github.com/Dineshsoni02/trajcheck@v0.1.1"
```

`uv.lock` then holds the exact commit, so a moved tag cannot change what you get.

It needs Python 3.11 to 3.13, LangGraph 1.1.6 to 1.3.x and `langchain-core` 1.4.7 or newer.

## In the CI of another private repository

The `GITHUB_TOKEN` of a workflow can only read its own repository, so CI there cannot fetch the git tag. Commit the built wheel instead. This needs no key, token or secret.

**1. Build the wheel** in this repository, at the tag:

```bash
git checkout v0.1.1
uv build --wheel          # dist/trajcheck-0.1.1-py3-none-any.whl
shasum -a 256 dist/*.whl
```

**2. Add it** in the other repository:

```bash
mkdir -p vendor
cp /path/to/trajcheck-0.1.1-py3-none-any.whl vendor/
shasum -a 256 vendor/*.whl      # compare with the hash you were given
uv add --dev ./vendor/trajcheck-0.1.1-py3-none-any.whl
git add vendor pyproject.toml uv.lock
git status                      # check that .gitignore does not hide the wheel
```

uv writes the path to `pyproject.toml` and the SHA-256 to `uv.lock`. CI then needs nothing but `uv sync --locked`, which refuses a wheel with another hash.

Without uv, use a requirements file and `pip install --require-hashes -r requirements.txt`. Every other dependency then needs a hash too:

```text
./vendor/trajcheck-0.1.1-py3-none-any.whl --hash=sha256:<the hash>
```

**3. To update,** replace the file, run `uv remove --dev trajcheck` and add the new one.

The hash shows that the file did not change after it was added. It does not show who built it, so compare it with the hash from the builder the first time.

I ran the uv steps in an empty project: a clean install worked, and a changed wheel was refused. Two builds of the same source gave the same hash. I did not run the pip variant.
