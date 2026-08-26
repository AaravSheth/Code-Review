# Automatic review on every push and pull request

This sets up CodeSentinel so that **every push and every pull request is reviewed
automatically**, and optionally so that **a pull request cannot be merged** while
critical or high-severity findings are open.

---

## What is actually enforceable

Be clear about this before you rely on it, because one common expectation is not
achievable on github.com.

| Goal | Possible? | Mechanism |
| --- | --- | --- |
| Review every push automatically | Yes | Webhook → this app |
| Review every pull request automatically | Yes | Webhook → this app |
| Post a pass/fail status on the commit | Yes | GitHub Check Run |
| **Block merging** into `main` until it passes | **Yes** | Branch protection + required status check |
| Block a `git push` locally, before it leaves the machine | Yes | `codesentry install-hooks` |
| Have **github.com** reject a `git push` server-side | **No** | `pre-receive` hooks are GitHub Enterprise Server only |

So the enforceable gate is **the merge**, not the push. Anyone claiming a
third-party scanner can reject a push to github.com is mistaken. In practice
blocking the merge is the control that matters: code can sit on a feature branch,
but it cannot reach `main`.

---

## Part 1 — Enable automatic review (2 minutes)

### Prerequisites

1. Your account is **approved** (Admin approves it, or you are the admin).
2. GitHub is connected in **Settings → GitHub access**.
3. Your token can manage webhooks. For a fine-grained token that means:
   - **Webhooks: Read and write**
   - **Contents: Read-only**
   - **Pull requests: Read-only**
   - **Checks: Read and write** ← needed to post the pass/fail status
   
   You must also have **admin** access to the repository. GitHub enforces this,
   so a token alone is not enough on a repo you do not administer.

### Steps

1. Open **Repositories**.
2. Find the repository.
3. In its card, under **Auto-review on push & PR**, click **Enable**.

That is all. No environment variables, no manual GitHub configuration.

The app creates a webhook subscribed to `push` and `pull_request` events, signs
deliveries with a secret derived for your account, and from then on every push and
pull request produces a scan in your dashboard plus a GitHub check on the commit.

### What you should see

- In the app: the toggle reads **Enabled — every push and pull request is reviewed**
- On GitHub: **Settings → Webhooks** now lists one webhook pointing at
  `https://<your-app>/api/webhooks/github?u=...`

### If Enable fails

| Message | Cause | Fix |
| --- | --- | --- |
| `Not permitted on this repository` | No admin access, or the token lacks Webhooks: Read and write | Grant the scope, or ask a repo admin |
| `GitHub not connected` | No token stored | Settings → GitHub access → add a token |
| `Automatic review is unavailable on this deployment` | Server has no `SUPABASE_SERVICE_ROLE_KEY` | Set it in the deployment environment |
| `Could not determine this deployment's public URL` | Not running on a platform that exposes its host | Set `NEXT_PUBLIC_SITE_URL` |

---

## Part 2 — Verify a live delivery

Do this once per repository, so you know it works rather than assuming it does.

### 1. Push a commit

```bash
cd /path/to/your/repo
git commit --allow-empty -m "test: codesentinel webhook"
git push
```

### 2. Check GitHub received and delivered it

**GitHub → your repo → Settings → Webhooks → click the CodeSentinel webhook →
Recent Deliveries**

Open the newest delivery:

- **Response 200** with a JSON body containing `"ok": true` → working.
- **Response 401 `Invalid signature`** → the hook was created against a different
  deployment, or the server's `SUPABASE_SERVICE_ROLE_KEY` changed since. Disable
  and re-enable auto-review to recreate it.
- **Response 503** → the server cannot sign deliveries. Check
  `SUPABASE_SERVICE_ROLE_KEY` is set.
- **Response 500** → open the scan in the dashboard; the failure reason is
  recorded on it.
- **No delivery at all** → the webhook is not installed. Re-run Part 1.

You can also press **Redeliver** to retry without pushing again.

### 3. Check the app

**Dashboard → Recent scans.** A new scan appears with source `webhook-push`
(or `webhook-pr`). It should reach `completed`, never sit at `queued`.

### 4. Check the commit on GitHub

The commit shows a check named **CodeSentinel security review**:

- Green when there are no critical or high findings
- Red when there are, with the grade, a severity table, the top findings with
  `file:line`, and a link to the full report

### Timing

A review takes roughly 5–40 seconds depending on repository size. GitHub allows
10 seconds for a webhook response before it records a timeout; the delivery may
show as timed out while the scan still completes correctly in the dashboard. That
is expected and harmless.

---

## Part 3 — Block merges until the review passes

This is the actual gate.

1. **GitHub → your repo → Settings → Branches**
2. **Add branch protection rule** (or edit the existing rule for `main`)
3. Branch name pattern: `main`
4. Tick **Require status checks to pass before merging**
5. Tick **Require branches to be up to date before merging**
6. In the search box, find and select **CodeSentinel security review**
   
   The check only appears in that list *after it has run at least once* on this
   repository. If it is missing, open a pull request first, let the review run,
   then come back.
7. **Create** / **Save changes**

From now on a pull request with a critical or high finding shows a red check and
GitHub refuses to merge it.

### Recommended extras

- **Do not allow bypassing the above settings** — otherwise admins skip the gate
- **Require a pull request before merging** — otherwise direct pushes to `main`
  never face a gate at all

### Choosing what blocks

The check currently fails when `critical + high > 0`. Medium, low and info are
reported but do not block. To change that, edit the `blocking` calculation in
`web/src/app/api/webhooks/github/route.ts`.

---

## Part 4 — Also block locally, before the push

Branch protection stops a bad merge. This stops a bad push leaving the machine at
all, which is much faster feedback.

```bash
cd /path/to/your/repo
codesentry install-hooks --fail-on high
```

Installs two hooks:

- **pre-commit** — reviews the staged diff. Stops a secret entering history at all.
- **pre-push** — reviews everything the branch adds, plus git history. Catches a
  secret committed earlier in the branch.

```bash
codesentry install-hooks --fail-on critical   # block only on critical
codesentry install-hooks --no-pre-commit      # pre-push only
codesentry uninstall-hooks                    # remove
```

Honest limitations: `git commit --no-verify` and `git push --no-verify` bypass
hooks, and hooks only protect people who installed them. Treat local hooks as
fast feedback and branch protection as the real control.

---

## Part 5 — Turn it off

- **Per repository:** Repositories → the repo → **Disable**
- **Manually:** GitHub → repo → Settings → Webhooks → delete the CodeSentinel hook
- **Stop blocking merges:** Settings → Branches → remove the required status check

---

## How it works, and why it is safe

```
push / PR ──▶ GitHub ──▶ POST /api/webhooks/github?u=<account>
                              │
                              ├─ 1. verify HMAC-SHA256 signature  ◀── rejects forgeries
                              ├─ 2. resolve the owning account
                              ├─ 3. check daily quota
                              ├─ 4. run the review
                              ├─ 5. save scan + findings
                              └─ 6. POST a GitHub Check Run
```

- **Signature verification happens before any work.** An unsigned or wrongly
  signed request is rejected outright, because this endpoint triggers outbound
  requests and database writes.
- **The signing secret is derived per account** with HMAC-SHA256 over a
  server-side key, rather than one secret shared by every user. A leak affecting
  one repository's hook cannot be used to forge deliveries for another account.
- **The `?u=` account id is not a secret and is not trusted on arrival.** It only
  selects which secret to verify against. A forged id fails the signature check.
  Once the signature verifies, the account is proven.
- **Quota is enforced**, so a push loop cannot drain AI credits.
- **Secrets are redacted before anything reaches the AI provider**, so a
  credential in your code is reported without being transmitted.
- **Your code is never executed.** It is read through the GitHub API only.

---

## Troubleshooting

**Scan appears but has 0 findings and 0 files analysed**
Not a clean result. Nothing reviewable was found — lockfiles, binaries, `dist/`,
`node_modules/` and vendored directories are skipped. Confirm the branch contains
source files.

**Check never appears on the commit**
The token needs **Checks: Read and write**. Without it the scan still completes
and appears in the dashboard, but no GitHub status is posted.

**Nothing happens on push, but pull requests work**
The webhook may be subscribed to `pull_request` only. Disable and re-enable.

**`no approved CodeSentinel account is linked to this repository`**
The account that enabled the hook is no longer approved, or the hook predates the
`?u=` parameter. Disable and re-enable auto-review.

**Reviews stopped after redeploying**
If `SUPABASE_SERVICE_ROLE_KEY` changed, every derived secret changed with it.
Disable and re-enable auto-review on each repository.
