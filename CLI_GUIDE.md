# CodeSentinel CLI — every command

Two modes, and the difference matters:

| | `remote` (hosted) | `scan` / `check` / `review-pr` (local) |
| --- | --- | --- |
| Where the review runs | CodeSentinel's server | Your machine |
| AI provider key needed | **No** — the server's is used | Yes, for the AI pass |
| Results in the dashboard | Yes | No |
| Counts against your quota | Yes | No |
| Works offline | No | Yes (without the AI pass) |
| Sends code off the machine | Yes, to GitHub + the server | Only to your AI provider |

Use `remote` for convenience. Use `scan` for code you would rather not send to a
hosted service.

---

## Install

```bash
python3 -m pip install --user "git+https://github.com/Ravi-H-Bhatt/Code-Review.git"
```

Use `python3 -m pip`, not a bare `pip` — on macOS `pip` is usually not on PATH.

### Put `codesentry` on your PATH

`--user` installs the executable somewhere macOS does not search, which produces
`zsh: command not found: codesentry`. One time:

```bash
echo 'export PATH="$(python3 -m site --user-base)/bin:$PATH"' >> ~/.zshrc
source ~/.zshrc
codesentry --version
```

Using bash? Use `~/.bash_profile` instead.

Prefer not to edit your shell profile? Every command below also works as:

```bash
python3 -m codesentry.cli <command>
```

### Upgrade

```bash
python3 -m pip install --user --force-reinstall \
  "git+https://github.com/Ravi-H-Bhatt/Code-Review.git"
```

---

## Connect (hosted mode)

```bash
codesentry login
```

Copy the token from **Settings → Command line → Copy CLI token**, paste it at the
prompt, press Enter.

**Nothing appears on screen while you paste — that is deliberate.** A character
count confirms it registered:

```
Received 1368 characters.
Connected as you@example.com
Role   : admin
Quota  : unlimited (administrator)
GitHub : connected as your-github-login
```

Skip the prompt entirely:

```bash
codesentry login --token "eyJhbGci..."           # inline
codesentry login --token-file ~/token.txt        # from a file
echo "$CODESENTRY_TOKEN" | codesentry login      # piped, good for CI
```

The token is a session token and expires in about an hour. When it does, click
**Copy CLI token** again — each click mints a fresh one. For CI, set the
`CODESENTRY_TOKEN` environment variable instead of running `login`.

```bash
codesentry whoami            # who am I, and is it still valid?
codesentry whoami --offline  # stored values only, no network
codesentry logout            # forget credentials on this machine
```

Credentials live in `~/.codesentry/credentials.json`, mode `0600`.

---

## Hosted review — `remote`

No AI key needed. Results appear in your dashboard.

```bash
# whole default branch
codesentry remote owner/repo

# a single pull request (faster and more precise)
codesentry remote owner/repo --pr 42

# full URLs work too
codesentry remote https://github.com/owner/repo
```

### Output formats

```bash
codesentry remote owner/repo                          # rich console panels
codesentry remote owner/repo -f json                  # JSON to stdout
codesentry remote owner/repo -f markdown              # Markdown to stdout
codesentry remote owner/repo -f markdown -o report.md # write to a file
codesentry remote owner/repo -f json -o report.json
```

For a PDF, open the scan in the dashboard and click **Download report**.

```bash
# point at a different deployment
codesentry remote owner/repo --api-url https://your-app.vercel.app
```

Private repositories work if you connected a GitHub token in Settings — the
server uses it on your behalf.

---

## Local review — `scan`

Runs entirely on your machine.

```bash
codesentry scan .                                   # current directory
codesentry scan ~/code/my-project                   # a path
codesentry scan --url https://github.com/owner/repo # clone and scan
codesentry scan --url owner/repo --ref develop      # a specific branch
```

### Upload local scans to dashboard (NEW)

After running `codesentry login`, you can upload local scan results to the dashboard:

```bash
codesentry scan . --upload
```

This combines the benefits of local scanning with dashboard visibility:
- Scans run on your machine (code never leaves except for AI analysis)
- Uses the server's AI provider (no local API keys needed)
- Results appear in your dashboard alongside remote scans
- Full findings, risk scores, and grades are preserved
- Works with local paths that aren't on GitHub

**Authentication required:** You must be logged in (`codesentry login`) to use `--upload`.

**Note:** Without `--upload`, scans are local-only and don't appear in the dashboard.

### Controlling output and noise

```bash
codesentry scan . --min-severity high      # ignore medium and below
codesentry scan . -f json -o results.json
codesentry scan . -f markdown -o report.md
codesentry scan . -f sarif -o results.sarif   # for GitHub code scanning
codesentry scan . --verbose
```

### Speed

```bash
codesentry scan . --no-llm       # patterns and secrets only; very fast
codesentry scan . --no-static    # skip bandit / ruff / semgrep
codesentry scan . --no-history   # skip git history scanning
```

`--no-llm` is the one to reach for when you want an instant answer, or when you
have no AI key configured.

### As a CI gate

```bash
codesentry scan . --fail-on high
```

Exit codes:

| Code | Meaning |
| --- | --- |
| `0` | Clean, or nothing at/above `--fail-on` |
| `1` | Findings at or above `--fail-on` |
| `2` | The scan could not run |

---

## Review a pull request locally — `review-pr`

Analyses only the lines the pull request adds.

```bash
codesentry review-pr owner/repo 42
codesentry review-pr owner/repo 42 --no-static
codesentry review-pr owner/repo 42 -f markdown -o pr-42.md
codesentry review-pr owner/repo 42 --fail-on high
codesentry review-pr owner/repo 42 --comment      # post the report as a PR comment
```

`--comment` needs `GITHUB_TOKEN` with **pull-requests: write**. It updates its
previous comment in place rather than posting a new one each push.

Fork pull requests are supported: the head repository is cloned, not the base.

---

## Review before you commit — `check`

```bash
codesentry check                        # staged changes
codesentry check --scope branch         # everything the branch adds
codesentry check --fail-on high
codesentry check --quiet
```

---

## Block risky commits and pushes — hooks

```bash
cd /path/to/your/repo
codesentry install-hooks --fail-on high
```

- **pre-commit** reviews the staged diff
- **pre-push** reviews the whole branch plus git history

```bash
codesentry install-hooks --fail-on critical
codesentry install-hooks --no-pre-commit     # pre-push only
codesentry uninstall-hooks
```

`--no-verify` bypasses hooks, so pair this with branch protection — see
`AUTO_REVIEW.md`.

---

## Plain English — `ask`

Describe what you want. The request is parsed **deterministically** and the plan
is shown before anything runs, so an ambiguous sentence never silently scans the
wrong thing.

```bash
codesentry ask "check auth.py and settings.py for hardcoded secrets"
codesentry ask "scan all python files, critical only"
codesentry ask "review what I'm about to commit"
codesentry ask "quick scan, skip the LLM"
codesentry ask "scan this repo and write markdown to report.md"
codesentry ask "explain rule inject.os-system"
```

The `ask` keyword is optional when the input is clearly a sentence:

```bash
codesentry "check the api folder for sql injection"
```

Useful flags:

```bash
codesentry ask "scan everything" --dry-run   # show the plan and stop
codesentry ask "scan everything" --yes       # skip confirmation
codesentry ask "scan everything" -f json
```

`ask` runs **locally**, so it uses your own AI key for the AI pass. For a hosted
review use `remote`.

---

## Utilities

```bash
codesentry --version
codesentry --help
codesentry <command> --help

codesentry rules              # list every detection rule
codesentry llm-check          # show configured AI providers and prove each works
codesentry serve              # run the dashboard locally
codesentry mcp                # run as an MCP server for an AI coding agent
```

`llm-check` is the fastest way to confirm your keys work:

```
┏━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━┳━━━━━━━━━┓
┃ order ┃ provider ┃ model                    ┃ key   ┃ status  ┃
┡━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━╇━━━━━━━━━┩
│ 1     │ gemini   │ gemini-flash-lite-latest │ …G4Aw │ working │
│ 2     │ groq     │ openai/gpt-oss-120b      │ …s1FT │ working │
└───────┴──────────┴──────────────────────────┴───────┴─────────┘
```

---

## Environment variables

Only needed for **local** modes. Hosted `remote` needs none.

```bash
# AI providers (local modes only) — at least one for the AI pass
export GEMINI_API_KEY=...        # https://aistudio.google.com/apikey
export GROQ_API_KEY=...          # https://console.groq.com/keys
export LLM_PROVIDERS=gemini,groq # order; the first that answers is used

# GitHub — raises the API limit from 60 to 5,000 per hour, unlocks private repos
export GITHUB_TOKEN=ghp_...

# Hosted mode in CI, instead of `codesentry login`
export CODESENTRY_TOKEN=eyJhbGci...
export CODESENTRY_API_URL=https://your-app.vercel.app

# Tuning
export MIN_SEVERITY=low
export SCAN_TIMEOUT_SECONDS=300
export LLM_MAX_FILES=12
```

A `.env` file in the working directory is read automatically.

---

## Common problems

**`zsh: command not found: codesentry`**
Not on PATH. See the install section, or use `python3 -m codesentry.cli`.

**`zsh: command not found: pip`**
Use `python3 -m pip`.

**Pasting the token shows nothing**
Correct — it is hidden. Paste once, press Enter, and look for the character count.
If Enter genuinely does nothing, you are on a build from before that fix; upgrade.

**`Your session has expired`**
Copy a fresh token from Settings and run `codesentry login` again.

**`This account is not approved for scanning yet`**
An administrator must approve it first.

**`GitHub API rate limit reached`**
Set `GITHUB_TOKEN`, or connect a token in Settings for hosted mode.

**`Repository not found`**
If it is private, you need a token with access to it.

**`That host resolves to a non-public address`**
The SSRF guard. Only public forges are scannable by URL; use `codesentry scan
/local/path` for anything else.

**`Nothing was analysed`**
Not a clean result — no reviewable source files were found. Lockfiles, binaries,
`dist/`, `node_modules/` and vendored directories are skipped by design.

---

## Cheat sheet

```bash
# hosted, no AI key needed
codesentry login
codesentry remote owner/repo
codesentry remote owner/repo --pr 42
codesentry remote owner/repo -f markdown -o report.md

# local
codesentry scan .
codesentry scan . --no-llm --fail-on high
codesentry review-pr owner/repo 42
codesentry check

# plain English
codesentry ask "check the api folder for sql injection"

# guard rails
codesentry install-hooks --fail-on high

# diagnostics
codesentry whoami
codesentry llm-check
codesentry rules
```
