# TrapR vaults

Your private home for [TrapR](https://github.com/jaykrishna316/TrapR): it marks your repositories, keeps each one's
secret vault here, and hunts GitHub for copies of your code every week. Setup takes about five minutes, needs one
token, and nothing is downloaded. Your keys and vaults stay in this repository, in your own account.

> **Keep this repository private.** Vaults hold the secret key that proves the marks are yours. Every workflow
> here checks that the repository is private and refuses to run otherwise.

## Setup

### 1. Make your copy

Click **Use this template**, then **Create a new repository**. Pick yourself as the owner, give it a name such as
`trapr-vaults`, choose **Private**, and create it.

### 2. Add one token

Make a fine-grained personal access token at
[github.com/settings/personal-access-tokens/new](https://github.com/settings/personal-access-tokens/new):

| Setting | Value |
|---|---|
| Resource owner | You (or the organization that owns the repositories you'll protect) |
| Expiration | The longest GitHub offers. Put a reminder in your calendar a week before it ends. |
| Repository access | **Only select repositories**: this vaults repository, plus every repository you'll protect |
| Contents | Read and write |
| Pull requests | Read and write |
| Workflows | Read and write (lets protect add the `trapr-gate` check to its pull request) |
| Actions | Read-only (lets the weekly health check see this repository's runs) |

In this repository, open **Settings**, **Secrets and variables**, **Actions**, click **New repository secret**,
name it `TRAPR_TOKEN` and paste the token.

The same token does everything: protect, the weekly hunt's code search, the sync, and the health check. When you
protect another repository later, first add it to the token's repository list (edit the token, **Repository
access**). An expired token, or a repository missing from it, makes the weekly run fail with a clear message, so it
never looks like a quiet week.

### 3. Run protect

Open **Actions**, **trapr protect**, **Run workflow**, and type the repository to protect as `owner/name`. You can
also give an SPDX license id (for example `MIT`) and a copyright holder for file headers; leave them empty for
build references only.

It takes a minute or two. Protect:

1. makes a secret key on GitHub's runner and commits the vault to `vaults/` in this repository,
2. opens a pull request on your repository with a build-reference comment in each source file and three small
   canary functions,
3. adds the `trapr-gate` check to that pull request,
4. adds the repository to `trapr-sync.json`, so files you add later get marked too,
5. starts the first hunt.

### 4. Merge the pull request

Review the pull request on your repository and merge it. Then wire each canary into real code, so a copier
can't delete it without breaking something. The pull request lists them.

### 5. Done

When the first hunt finishes (usually within a few minutes), it posts its result on an issue here called **TrapR weekly hunt**. From then on it
runs every Sunday. **Watch** this repository (Watch, All activity) to get each result by email.

## What happens each week

- **Hunt** (Sundays): searches GitHub code, forks, PyPI and npm for copies, using every vault in `vaults/`. Each
  new suspect repository gets an issue of its own; the weekly issue gets a comment with one row per project.
- **Triage**: label a suspect issue `trapr:credited`, `trapr:allowed` or `trapr:dismissed`, or just close it. It
  isn't raised again unless the evidence grows. Decisions are kept in `trapr-findings.json`.
- **Health check**: after every hunt, `trapr doctor` checks each vault, the token, the gate and the last runs. It
  fails the run on a real problem, and GitHub emails you about the failed run.
- **Sync** (every 6 hours): marks new files on each protected repository with a comment-only commit and keeps the
  fingerprints current.

## Recommended

- **Make `trapr-gate` a required check.** On each protected repository, open **Settings**, **Rules**,
  **Rulesets**, add a branch ruleset for the default branch with **Require status checks to pass**, and add
  `trapr-gate`. Then unmarked files can't merge. Rulesets work on public repositories, and on private ones with a
  paid GitHub plan.
- **Instant marking (optional).** Without it, the sync marks a new pull request's files within 6 hours. To mark them
  at once, make a second fine-grained token with access to **only this vaults repository** and **Actions: Read and
  write**, and save it as `TRAPR_DISPATCH_TOKEN` in each protected repository's Actions secrets. It can start the
  sync but can't read your vaults.

## Files

| Path | What it is |
|---|---|
| `vaults/` | One `<project>.trapr-vault.md` per protected repository, written by protect. Never copy one anywhere public. |
| `vaults/trapr.toml` | Optional hunt policy for every vault: owners and repos to ignore, sources, thresholds. All commented out by default. |
| `trapr-sync.json` | Which repositories and branches the sync keeps marked. Protect adds to it. |
| `trapr-findings.json` | The findings ledger, created by the first hunt. |
| `.github/workflows/` | The protect, hunt and sync workflows, and **trapr add gate**, which adds the gate later if protect couldn't. |
| `.github/trapr/trapr_template.py` | Small glue script the workflows use: registers projects, adds the gate, runs the health check. |

To keep another branch marked, add it to the project's `branches` list in `trapr-sync.json`.

## Upgrading TrapR

The workflows call TrapR at a fixed commit, so a release can't change under you:

```
jaykrishna316/TrapR@7b4f8c940db9657fff03d2e3b309a2846efffbe1   # v2.0.0
```

To upgrade, look up the commit of the new release tag (`git ls-remote https://github.com/jaykrishna316/TrapR
refs/tags/vX.Y.Z`) and replace the commit and the version comment in the workflows (search for `7b4f8c9`). The `trapr-gate` workflow
in each protected repository names its version too (`gate@v2.0.0`).

## When something goes wrong

| You see | What to do |
|---|---|
| "Nothing to do: no vaults yet" | Run **trapr protect** (step 3). |
| "Add the TRAPR_TOKEN secret first" | Step 2. |
| The health check says it can't read a repository | The token has expired or doesn't include that repository. Make a new token (step 2) and update the `TRAPR_TOKEN` secret. |
| "trapr-gate: not added yet" in the protect run's summary | The token lacks **Workflows: Read and write** on that repository. Add it to the token, then run **trapr add gate** (Actions) with the repository's name. |
| Protect says the repository is already protected | It already has a vault here, or already carries TrapR marks. Protect each repository once. |
| "is not private" | Make this repository private (Settings, General, Danger Zone). TrapR runs only in a private repository. |

Anyone with read access to this repository can read your vault keys, so add collaborators with care.

More about how TrapR marks, matches and grades copies: [TrapR's README](https://github.com/jaykrishna316/TrapR#readme).
