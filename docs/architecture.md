# Architecture

CodeSentinel AI is a security-first AI code review agent that combines deterministic static analysis with LLM-powered contextual reasoning.

## System Overview

```
┌──────────────────────────────────────────────────────────────┐
│                         Frontend (Next.js)                    │
│  - Dashboard, repositories, PR list, review details          │
│  - Server-side rendered, vanilla JS PWA                      │
│  - CSP: script-src 'self' (no unsafe-inline)                │
└────────────────────┬─────────────────────────────────────────┘
                     │ HTTPS/HTTP
                     ▼
┌──────────────────────────────────────────────────────────────┐
│                    Backend API (FastAPI)                      │
│  - Authentication (Supabase OAuth)                            │
│  - Repository management                                      │
│  - Review orchestration                                       │
│  - Webhook receiver                                          │
└─────────┬──────────────────────┬─────────────────────────────┘
          │                      │
          │ Enqueue              │ Store/Query
          ▼                      ▼
┌─────────────────┐    ┌──────────────────────┐
│  Redis Queue    │    │   PostgreSQL         │
│  (RQ/Celery)    │    │   (via Supabase)     │
│  - Job queue    │    │   - Users/profiles   │
│  - Idempotency  │    │   - Repositories     │
│  - Retry logic  │    │   - Reviews/findings │
└────────┬────────┘    │   - Webhook events   │
         │             │   - Audit logs       │
         │             └──────────────────────┘
         │ Dequeue
         ▼
┌──────────────────────────────────────────────────────────────┐
│                    Worker Process (Python)                    │
│  ┌────────────────────────────────────────────────────────┐  │
│  │              Review Engine Pipeline                     │  │
│  │                                                         │  │
│  │  1. URL Guard (SSRF protection)                        │  │
│  │  2. Repository Ingest (shallow clone, no execution)    │  │
│  │  3. Deterministic Analyzers                            │  │
│  │     - Secrets (regex + entropy + variable names)       │  │
│  │     - PII (email, phone, SSN, cards, Aadhaar)         │  │
│  │     - Insecure Patterns (injection, weak crypto)       │  │
│  │     - Dependencies (unpinned, HTTP sources)            │  │
│  │     - Git History (blobs + commit messages)            │  │
│  │  4. Static Tools (Ruff, Bandit, Semgrep)              │  │
│  │  5. Sanitizer (redaction + injection neutralization)   │  │
│  │  6. LLM Analysis (optional, structured output)         │  │
│  │  7. Validation (evidence, line ranges, file paths)     │  │
│  │  8. Deduplication (fingerprint-based)                  │  │
│  │  9. Confidence Calculation                             │  │
│  │  10. Storage                                           │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
         │
         │ Optional
         ▼
┌──────────────────────────────────────────────────────────────┐
│                      GitHub API                               │
│  - Post review comments (if configured)                       │
│  - Inline findings on PR diff                                │
│  - Status checks                                             │
└──────────────────────────────────────────────────────────────┘
```

## Component Responsibilities

### Frontend (Next.js + React + TypeScript)

**Purpose**: Modern, responsive PWA for multi-user dashboard

**Tech Stack**:
- Next.js 15 (App Router, Server Components)
- React 19
- TypeScript 5
- Tailwind CSS 3
- Supabase Auth (Google OAuth)

**Pages**:
- `/login` - GitHub OAuth connection
- `/dashboard` - Stats overview, recent reviews
- `/repositories` - Repository list, enable/disable reviews
- `/repositories/[id]` - Repository details, PR history
- `/pull-requests` - All PR reviews across repositories
- `/reviews/[id]` - Individual review with findings
- `/findings` - All findings, filterable by severity/category
- `/settings` - User preferences, GitHub connection, review policy

**Security**:
- CSP `script-src 'self'` (no `unsafe-inline`)
- All user content escaped via `textContent`
- No inline event handlers
- Session tokens in `sessionStorage` (not `localStorage`)
- HTTPS-only cookies with `HttpOnly`, `SameSite=Strict`

### Backend API (FastAPI)

**Purpose**: REST API, authentication, orchestration

**Endpoints**:

```
POST   /api/auth/github          # OAuth callback
GET    /api/auth/me              # Current user
POST   /api/auth/logout          # Sign out

GET    /api/repositories         # List user's repositories
POST   /api/repositories         # Add repository
GET    /api/repositories/{id}    # Repository details
PATCH  /api/repositories/{id}    # Update settings
DELETE /api/repositories/{id}    # Remove repository

GET    /api/pull-requests        # List PRs across repos
GET    /api/pull-requests/{id}   # PR details
POST   /api/reviews              # Trigger manual review
GET    /api/reviews/{id}         # Review details
PATCH  /api/reviews/{id}/findings/{fid} # Update finding status

GET    /api/dashboard/stats      # Dashboard metrics
GET    /api/settings             # User settings
PATCH  /api/settings             # Update settings

POST   /webhooks/github          # Webhook receiver (idempotent)
```

**Authentication**:
- Supabase JWT verification
- Row-level security (RLS) via user JWT
- Admin endpoints require `role=admin` in `profiles` table
- Profile cached 15s, invalidated on mutations

**Rate Limiting**:
- Per-user: 20 requests/hour (authenticated)
- Per-IP: 20 requests/hour (anonymous)
- Redis-backed sliding window

### Worker (Python + RQ)

**Purpose**: Asynchronous review execution

**Queue**: `reviews` queue in Redis

**Job Structure**:
```python
{
    "repository_url": "https://github.com/owner/repo",
    "pr_number": 42,  # None for full-repo scan
    "owner_id": "user_abc123",
    "timeout": 600,  # seconds
    "retry": 3,
}
```

**Job Lifecycle**:
1. **Queued**: Job created, waiting for worker
2. **Running**: Worker processing
3. **Completed**: Review finished, results stored
4. **Failed**: Error occurred, retry scheduled
5. **Cancelled**: User cancelled

**Retry Policy**:
- Max retries: 3
- Exponential backoff: 5s, 25s, 125s
- Dead-letter: Failed jobs kept 24h

**Concurrency**: Configurable via `MAX_CONCURRENT_SCANS` (default: 2)

### Review Engine

**Purpose**: Core analysis pipeline

**Analyzer Chain**:

1. **URL Guard** (`security/url_guard.py`)
   - SSRF protection
   - Scheme allowlist (`https` only)
   - Host allowlist (GitHub, GitLab, Bitbucket, Codeberg, Sourcehut)
   - DNS resolution + private IP rejection
   - Path validation

2. **Repository Ingest** (`ingest/repo.py`)
   - Shallow clone (`--depth 1` or `--depth 300`)
   - No submodules (`--no-recurse-submodules`)
   - No symlinks (`core.symlinks=false`)
   - No `ext::` transports (`protocol.ext.allow=never`)
   - No credential helpers (`credential.helper=`)
   - Hard timeout (120s)
   - Size limits (120 MiB total, 1 MiB/file, 6000 files)

3. **Deterministic Analyzers** (`analyzers/`)
   - **Secrets**: Regex patterns (14 vendors) + entropy + variable names
   - **PII**: Email, phone, SSN, credit cards (Luhn), Aadhaar (Verhoeff), IBAN
   - **Insecure Patterns**: ~30 curated rules (injection, weak crypto, CI pwn)
   - **Dependencies**: Unpinned versions, HTTP sources, install hooks
   - **Git History**: Historical blobs + commit messages

4. **Static Tools** (`analyzers/static_tools.py`)
   - **Ruff**: Linting + formatting
   - **Bandit**: Security scanning
   - **Semgrep**: Pattern matching (optional, large install)

5. **Sanitizer** (`llm/sanitizer.py`)
   - Secret redaction (before LLM)
   - Prompt injection neutralization (7 signature families)
   - Nonce fencing (128-bit random delimiter)
   - Invisible character stripping

6. **LLM Analysis** (`llm/client.py`)
   - Optional (deterministic analyzers always run)
   - Structured JSON output (Pydantic schema)
   - Evidence validation (file paths, line ranges)
   - Hallucination rejection (unknown files/lines dropped)
   - Max 40 findings per call
   - Rule ID forced to `llm.` prefix

7. **Deduplication** (`review/engine.py`)
   - Fingerprint: `SHA256(repo + file_path + normalized_rule + title + evidence)`
   - Tracks first_seen, last_seen, status (open/resolved/reopened)

8. **Confidence Calculation**
   - Factors: Static analyzer agreement, AI confidence, evidence quality, rule match
   - Thresholds: Low (dashboard only), Medium (dashboard + summary), High (eligible for GitHub comment)

### Database (PostgreSQL via Supabase)

**Tables**:

```sql
-- Users (managed by Supabase Auth)
auth.users (email, created_at, ...)

-- User profiles (RLS enforced)
public.profiles (
    user_id UUID PRIMARY KEY,
    role TEXT DEFAULT 'user',  -- 'user' | 'admin'
    status TEXT DEFAULT 'pending',  -- 'pending' | 'approved' | 'suspended'
    approved_by UUID,
    approved_at TIMESTAMPTZ,
    scan_quota_per_day INT DEFAULT 10,
    created_at TIMESTAMPTZ
)

-- Repositories
public.repositories (
    id UUID PRIMARY KEY,
    user_id UUID REFERENCES profiles(user_id),
    full_name TEXT NOT NULL,  -- 'owner/repo'
    url TEXT NOT NULL,
    review_enabled BOOLEAN DEFAULT false,
    auto_comment BOOLEAN DEFAULT false,
    min_severity TEXT DEFAULT 'high',  -- 'critical' | 'high' | 'medium' | 'low'
    created_at TIMESTAMPTZ,
    updated_at TIMESTAMPTZ
)

-- Pull requests
public.pull_requests (
    id UUID PRIMARY KEY,
    repository_id UUID REFERENCES repositories(id),
    number INT NOT NULL,
    title TEXT,
    author TEXT,
    url TEXT,
    created_at TIMESTAMPTZ,
    UNIQUE(repository_id, number)
)

-- Reviews
public.reviews (
    id UUID PRIMARY KEY,
    user_id UUID REFERENCES profiles(user_id),
    repository_id UUID REFERENCES repositories(id),
    pr_id UUID REFERENCES pull_requests(id),
    status TEXT NOT NULL,  -- 'queued' | 'running' | 'completed' | 'failed'
    job_id TEXT,
    findings_count INT DEFAULT 0,
    critical_count INT DEFAULT 0,
    high_count INT DEFAULT 0,
    duration_ms INT,
    error TEXT,
    created_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
)

-- Findings
public.findings (
    id UUID PRIMARY KEY,
    review_id UUID REFERENCES reviews(id),
    severity TEXT NOT NULL,
    category TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    file_path TEXT NOT NULL,
    line_start INT,
    line_end INT,
    title TEXT NOT NULL,
    description TEXT,
    recommendation TEXT,
    confidence FLOAT,
    fingerprint TEXT NOT NULL,  -- SHA-256/12 for deduplication
    status TEXT DEFAULT 'open',  -- 'open' | 'resolved' | 'false_positive' | 'ignored'
    created_at TIMESTAMPTZ,
    UNIQUE(review_id, fingerprint)
)

-- Webhook events (idempotency)
public.webhook_events (
    id UUID PRIMARY KEY,
    delivery_id TEXT UNIQUE NOT NULL,
    event_type TEXT NOT NULL,
    installation_id TEXT,
    repository_id INT,
    repository_full_name TEXT,
    pr_number INT,
    action TEXT,
    status TEXT NOT NULL,
    job_id TEXT,
    error TEXT,
    received_at TIMESTAMPTZ,
    processed_at TIMESTAMPTZ
)

-- Audit log
public.audit_logs (
    id UUID PRIMARY KEY,
    user_id UUID,
    action TEXT NOT NULL,
    resource_type TEXT,
    resource_id UUID,
    details JSONB,
    ip_address TEXT,
    created_at TIMESTAMPTZ
)
```

**Row-Level Security (RLS)**:
```sql
-- Users can only see their own data
ALTER TABLE profiles ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can view own profile" ON profiles
    FOR SELECT USING (auth.uid() = user_id);

ALTER TABLE repositories ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can view own repositories" ON repositories
    FOR SELECT USING (auth.uid() = user_id);

ALTER TABLE reviews ENABLE ROW LEVEL SECURITY;
CREATE POLICY "Users can view own reviews" ON reviews
    FOR SELECT USING (auth.uid() = user_id);

-- Admins can view all profiles
CREATE POLICY "Admins can view all profiles" ON profiles
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM profiles
            WHERE user_id = auth.uid() AND role = 'admin'
        )
    );
```

## Deployment

### Development (Docker Compose)

```bash
docker-compose up
```

Services:
- `frontend`: http://localhost:3000
- `backend`: http://localhost:8000
- `worker`: Background process
- `postgres`: Port 5432
- `redis`: Port 6379

### Production (AWS Example)

```
CloudFront (CDN)
    ↓
ALB (Load Balancer)
    ↓
ECS Fargate
    ├─ Frontend (Next.js)
    ├─ Backend (FastAPI)
    └─ Worker (Python + RQ)
    ↓
RDS PostgreSQL (or Supabase hosted)
ElastiCache Redis
Secrets Manager (API keys)
CloudWatch (Logs + Metrics)
```

**Security Hardening**:
- Non-root user in containers
- Read-only filesystem where possible
- CPU/memory limits
- No network access for workers (except outbound HTTPS)
- HSTS headers
- CSP headers
- Rate limiting via WAF

## Security Boundaries

### Trust Zones

**Trusted**:
- User input (after authentication + authorization)
- Database content (protected by RLS)
- Backend internal state

**Untrusted**:
- Repository content (all files, commit messages, metadata)
- LLM responses (validated against schema)
- External API responses

### Key Mitigations

1. **Prompt Injection**: Nonce fencing + neutralization + architectural (deterministic analyzers independent of LLM)
2. **SSRF**: URL guard with DNS resolution + private IP rejection
3. **RCE**: No code execution (clone + read only), sandboxed subprocesses
4. **Secret Leakage**: Redaction at 4 boundaries (before LLM, logging, rendering, persistence)
5. **XSS**: CSP `script-src 'self'`, `textContent` only, no inline handlers
6. **IDOR**: RLS + owner_id checks, 404 on unauthorized (not 403)
7. **Privilege Escalation**: Role read from DB (not JWT), admin trigger guards

## Performance

### Bottlenecks

1. **Git clone**: 120s timeout, shallow clone
2. **Static analyzers**: Run cheapest-first, wall-clock budget
3. **LLM API**: Rate-limited by provider, fallback chain (Gemini → Groq)
4. **Database**: Indexed on `user_id`, `repository_id`, `fingerprint`, `created_at`

### Caching

- Profile cache: 15s TTL
- Review results: 1h TTL (in-memory)
- Static analyzer results: Not cached (deterministic, fast)

### Scaling

- **Horizontal**: Add more workers (Redis queue distributes load)
- **Vertical**: Increase worker count per host (`MAX_CONCURRENT_SCANS`)
- **Database**: Connection pooling, read replicas
- **Redis**: Cluster mode for high availability

## Monitoring

### Metrics

- Review duration (p50, p95, p99)
- Findings per review
- Queue depth
- Worker utilization
- LLM latency + failures
- Static analyzer failures

### Alerts

- Worker crashes
- Queue backlog > 100
- LLM error rate > 10%
- Database connection errors
- Disk space < 10%

## Testing

See `tests/` directory:
- `test_security.py`: Prompt injection, SSRF, XSS, redaction
- `test_approval_gate.py`: Authorization, IDOR, privilege escalation
- `test_git_history_regressions.py`: Historical secret detection
- `test_analyzers.py`: Each analyzer independently
- `conftest.py`: Fixtures, mocks, test repositories
