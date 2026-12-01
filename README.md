# CodeSentry

A security-first AI code review agent. Point it at a repository and it scans the
**whole thing** — every file, plus git history — then reports what it finds through
a web dashboard, a CLI, CI annotations, or as a tool an AI agent can call.

You never paste code anywhere. You give it a repository URL, or run it against a
directory.

## Authors

- **Ravi H. Bhatt** ([@Ravi-H-Bhatt](https://github.com/Ravi-H-Bhatt)): original author
- **Aarav Sheth** ([@AaravSheth](https://github.com/AaravSheth)): co-developer and maintainer of this repository

---

## Why another scanner

Most review tools read the current diff. That leaves three real gaps, each of
which this project treats as a first-class detector:

**Git history.** Someone commits a credential, notices, and removes it in a
follow-up commit. The working tree is clean, so a diff scanner reports nothing —
but git is append-only, and the old blob is still fetchable by anyone who clones
the repository. The credential is fully exposed and the scan says "clean". This is
the single most commonly missed exposure, so CodeSentry walks historical blobs too.

**Commit messages.** A message like *"remove the API key that was hardcoded in
config.py — still in history, needs rotating"* is permanent, public, and hands a
reader a map: which secret, that it is still live, and where to look. Nothing in
the diff is wrong; the prose is the vulnerability. Diff scanners cannot see it
because the message is not part of the tree.

**Documentation and test fixtures.** Credentials get pasted into deployment guides
because a `.md` file does not feel like source code. Real customer records get
saved into `test_fixtures.py` to reproduce a bug. Both are routinely excluded from
scanning as "not code". CodeSentry scans them as aggressively as application code —
in practice this is where the worst findings are.

---

## What it detects

| Analyser | Finds |
|---|---|
| `secret-scanner` | Hardcoded credentials via vendor patterns, variable-name context, and Shannon entropy |
| `git-history-secrets` | Credentials surviving in git history but absent from HEAD |
| `git-history` | Commit messages that leak security detail or contain credentials |
| `pii-scanner` | Real personal data — emails, phones, cards (Luhn), Aadhaar (Verhoeff), SSN, IBAN |
| `insecure-patterns` | ~30 curated rules: injection, broken access control, weak crypto, CI/CD pwn-requests, container escapes |
| `dependency-audit` | Unpinned versions, plain-HTTP sources, install-time script hooks |
| `ruff` / `bandit` / `semgrep` | Established static analysis, wrapped and normalised |
| `llm-reviewer` | Logic bugs and correctness issues that pattern matching cannot reach |
| `injection-detector` | Content crafted to manipulate an AI reviewer |

### Three secret-detection strategies, not one

A Google app password is sixteen lowercase letters in four groups. Its entropy is
unremarkable and it matches no vendor prefix — so entropy checks and pattern
checks both miss it, and only the variable name gives it away. Conversely a bare
`AKIA…` in a Markdown file has no variable name, so only the pattern check sees
it. Running all three is what makes the difference between finding a real
credential and reporting a clean repository.

---

## Install

```bash
pip install -e ".[dev,static,web]"
```

Optional analysers degrade gracefully: a missing binary is reported as *skipped
with a reason*, never a crash.

---

## Use it

### 1. CLI — local directory

```bash
codesentry scan .
codesentry scan . --min-severity high
codesentry scan . --format sarif --out results.sarif
```

### 2. CLI — any public repository

```bash
codesentry scan --url https://github.com/owner/repo
codesentry scan --url owner/repo --ref develop
```

### 3. Web dashboard

```bash
codesentry serve
# http://127.0.0.1:8000 — paste a repo URL, watch progress, read the report
```

### 4. CI gate

```yaml
# .github/workflows/review.yml
name: CodeSentry
on: pull_request            # NOT pull_request_target — see SECURITY.md

permissions:
  contents: read
  security-events: write    # to upload SARIF
  pull-requests: write      # to comment

jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0    # history scanning needs full history

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - run: pip install -e ".[static]"

      - run: codesentry scan . --format sarif --out results.sarif --fail-on high

      - if: always()
        uses: github/codeql-action/upload-sarif@v3
        with:
          sarif_file: results.sarif
```

Findings then appear as annotations in the **Security → Code scanning** tab and
inline on the pull request diff.

### 5. As a tool for an AI agent (MCP)

```bash
codesentry mcp
```

Exposes `scan_directory`, `scan_repository_url` and `explain_rule` over the Model
Context Protocol, so Claude, Cursor, Kiro or any MCP client can call the scanner
directly and read structured findings.

```json
{
  "mcpServers": {
    "codesentry": { "command": "codesentry", "args": ["mcp"] }
  }
}
```

---

## Output formats

| Format | Use |
|---|---|
| `console` | Terminal, colour-coded by severity |
| `markdown` | Pull-request comment |
| `json` | Dashboard API, scripting |
| `sarif` | GitHub code scanning (SARIF 2.1.0) |

Exit codes: `0` clean · `1` findings at/above `--fail-on` · `2` scan failed.

---

## Security design

This tool ingests untrusted repositories from anonymous users, so it is itself a
target. The full analysis is in [SECURITY.md](SECURITY.md); the essentials:

- **Never executes scanned code.** No `npm install`, no `pip install`, no build
  step. Cloning and reading only. Executing a stranger's repository would be
  trivial RCE, and it is how scanning services get compromised.
- **SSRF-guarded input.** URLs are scheme/host allowlisted, then DNS-resolved and
  rejected if they point at private, loopback or link-local addresses — which is
  what stops `169.254.169.254` cloud-metadata reads.
- **Secrets never reach the LLM.** Redaction runs before prompt assembly, before
  logging, and before rendering. A found credential must not be leaked onward to a
  third-party API.
- **Prompt-injection resistant.** Repository content is fenced with an unguessable
  nonce and known injection phrasings are neutralised. Critically, the
  deterministic analysers run independently, so injected text can suppress LLM
  commentary but cannot suppress a secret or PII finding.
- **Model output is untrusted.** Replies are parsed as strict JSON against a
  schema; hallucinated file paths and out-of-range line numbers are discarded.
- **Hardened subprocesses.** External analysers run with `shell=False`, an
  argv list, a stripped environment containing no API keys, and a hard timeout.

---

## Architecture

```
                  ┌──────────────┐
  repo URL ──────▶│  url_guard   │  SSRF validation
                  └──────┬───────┘
                         ▼
                  ┌──────────────┐
                  │ ingest/repo  │  shallow clone, resource caps, no execution
                  └──────┬───────┘
                         ▼
              SourceFile[] + CommitInfo[]
                         │
        ┌────────────────┼────────────────┐
        ▼                ▼                ▼
   deterministic     git history      static tools
   analysers         analysers        (ruff/bandit/semgrep)
        │                │                │
        └────────────────┼────────────────┘
                         ▼
                 ┌───────────────┐
                 │ optional LLM  │  sanitised, redacted, schema-validated
                 └───────┬───────┘
                         ▼
                 ┌───────────────┐
                 │    engine     │  dedupe · severity gate · rank
                 └───────┬───────┘
                         ▼
        console · markdown · json · sarif · dashboard
```

Both scan modes share one analyser set. `SourceFile.reportable_lines` is the only
difference: `None` means full-repo, a line set means diff-only.

---

## Development

```bash
pytest                    # tests
ruff check src tests      # lint
mypy src                  # types
bandit -r src -q          # self-scan
codesentry scan .         # dogfood
```

## Known limitations

Stated plainly rather than glossed over:

- Regex rules produce false positives. Every finding carries a `confidence` field;
  treat `low` as "look at this", not "this is broken".
- Dependency checks read manifests only. Real CVE matching needs a vulnerability
  database and is not implemented.
- History scanning is bounded (`--depth 300`, capped blob count) so an interactive
  scan finishes. A very old leak in a large repository may sit outside that window.
- Credential *verification* — calling a provider to test whether a found key is
  live — is deliberately omitted. It is the most reliable way to eliminate false
  positives, but authenticating with someone else's credential on a hosted service
  is not something this project should do unprompted.
- The LLM pass is best-effort and non-deterministic. It never gates a result; the
  deterministic analysers do.

## Licence

MIT
