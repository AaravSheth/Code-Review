# 🚀 CodeSentinel AI - Quick Start Guide

Production-ready AI code review agent with Supabase + Next.js + Gemini/GPT

## 📋 Prerequisites

- **Node.js** 20+ and **npm**
- **Python** 3.11+
- **Supabase account** (free tier works!)
- **AI API Key** (Google Gemini or OpenAI)

## ⚡ Quick Setup (5 minutes)

### 1. Clone & Install

```bash
cd code-review-agent

# Install Python CLI
pip install -e .

# Install Web Dashboard
cd web
npm install
cd ..
```

### 2. Setup Supabase

1. Create project at [supabase.com](https://supabase.com)
2. Run SQL schema:
   ```bash
   # Copy schema to Supabase SQL Editor
   cat supabase/schema.sql
   ```
3. Get your credentials from Project Settings → API

### 3. Configure Environment

```bash
# Copy example env files
cp .env.example .env
cp web/.env.local.example web/.env.local

# Edit .env - Add your keys:
nano .env
```

**Required variables:**
```bash
# Supabase (from Project Settings → API)
NEXT_PUBLIC_SUPABASE_URL=https://xxxxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=eyJxxx...
SUPABASE_SERVICE_ROLE_KEY=eyJxxx...

# AI Provider (choose one)
GOOGLE_API_KEY=AIza...  # Get from https://makersuite.google.com/app/apikey
# OR
OPENAI_API_KEY=sk-...   # Get from https://platform.openai.com/api-keys

# Set provider
AI_PROVIDER=gemini  # or 'openai'
```

### 4. Enable Google Auth in Supabase

1. Go to Authentication → Providers in Supabase Dashboard
2. Enable **Google** provider
3. Add OAuth credentials:
   - Get from [Google Cloud Console](https://console.cloud.google.com)
   - Add authorized redirect: `https://your-project.supabase.co/auth/v1/callback`

### 5. Create First Admin User

```bash
# Start web dashboard
cd web
npm run dev
```

Visit http://localhost:3000 and sign in with Google.

Then promote yourself to admin in Supabase SQL Editor:

```sql
UPDATE public.profiles
SET role = 'admin', status = 'approved'
WHERE email = 'your-email@gmail.com';
```

## 🎯 Usage

### Scan from Dashboard

1. Open http://localhost:3000/dashboard
2. Click **"New Scan"**
3. Enter repository URL (e.g., `https://github.com/facebook/react`)
4. Click "Create Scan"
5. Copy the scan ID from the popup

### Run Scan with CLI

```bash
# Run the scan (uses AI for deep analysis)
codesentry scan --url https://github.com/owner/repo

# Or scan a local directory
codesentry scan /path/to/project

# Upload results to dashboard (coming soon)
codesentry scan --scan-id <id> --url https://github.com/owner/repo
```

### Review Pull Requests

```bash
# Scan a specific PR
codesentry review-pr owner/repo 123

# Output as JSON
codesentry scan --url https://github.com/owner/repo --format json --out report.json
```

## 🌟 Features

### ✅ Implemented

- **AI-Powered Analysis** - Gemini, GPT-4, or Claude
- **Security Scanning** - Secrets, SQL injection, XSS, auth issues
- **Code Quality** - Performance, maintainability, best practices
- **Pull Request Reviews** - Detailed PR analysis with recommendations
- **Web Dashboard** - Modern Next.js UI with Supabase
- **Admin Approval System** - Control who can scan
- **Daily Quotas** - Prevent abuse
- **Multi-Format Export** - JSON, Markdown, SARIF

### 🏗️ Architecture

```
┌─────────────────┐
│  Next.js Web    │ ← User creates scan
│   Dashboard     │
└────────┬────────┘
         │
         ↓ (saves to)
┌─────────────────┐
│    Supabase     │ ← Stores scans, findings, users
│   PostgreSQL    │
└────────┬────────┘
         │
         ↓ (CLI reads scan ID)
┌─────────────────┐
│  Python CLI     │ ← Executes scan with AI
│   codesentry    │
└────────┬────────┘
         │
         ↓ (uploads results)
┌─────────────────┐
│    Supabase     │ ← Findings saved
│    (again)      │
└─────────────────┘
```

## 📊 Dashboard Features

### Stats Overview
- Total scans performed
- Critical/High findings count
- Daily quota remaining
- Average scan time

### Recent Scans Table
- Repository name
- PR number (if applicable)
- Status (queued, running, completed, failed)
- Findings count by severity
- View detailed report

### Scan Details Page
- Full findings list with:
  - Severity badges
  - File location
  - Line numbers
  - AI recommendations
- Download reports (JSON, Markdown)
- Filter by severity

## 🔐 Security Features

1. **PII Redaction** - Removes personal info before AI analysis
2. **Secrets Detection** - Never sends API keys, tokens to AI
3. **Sandboxed Execution** - No arbitrary code execution
4. **URL Validation** - Only allows public GitHub repos
5. **Row-Level Security** - Supabase RLS policies protect data
6. **Admin Approval** - New users need approval

## 🎨 UI/UX Improvements

- **Gradient Design** - Modern blue/purple theme
- **Dark Mode** - Full dark theme support
- **Responsive** - Works on mobile, tablet, desktop
- **Loading States** - Smooth loading animations
- **Empty States** - Helpful messages when no data
- **Icon Badges** - Visual severity indicators
- **Smooth Transitions** - Hover effects, animations

## 🚀 Deploy to Production

### Deploy Frontend (Vercel)

```bash
cd web
vercel
```

Add environment variables in Vercel dashboard:
- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_ANON_KEY`

### Deploy Backend (Fly.io / Railway)

```bash
# Dockerfile is included
docker build -t codesentry .
```

Or use managed Python hosting:
- **Railway** - Connect GitHub repo, auto-deploy
- **Render** - Free tier available
- **Fly.io** - Global edge deployment

## 📚 Advanced Usage

### Custom AI Prompts

Edit `src/codesentry/llm/prompts.py` to customize:
- Severity thresholds
- Categories to focus on
- Report format

### Add Custom Analyzers

Create analyzer in `src/codesentry/analyzers/`:

```python
from codesentry.analyzers.base import Analyzer, Finding

class MyAnalyzer(Analyzer):
    def analyze(self, file):
        # Your logic
        yield Finding(...)
```

Register in `default_analyzers()`.

### Integrate with GitHub Actions

```yaml
# .github/workflows/code-review.yml
name: AI Code Review
on: [pull_request]

jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: '3.11'
      - run: pip install codesentry
      - run: codesentry scan . --fail-on high
        env:
          GOOGLE_API_KEY: ${{ secrets.GOOGLE_API_KEY }}
```

## 🐛 Troubleshooting

### "No space left on device" during npm install

```bash
npm cache clean --force
rm -rf ~/.npm
npm install
```

### Supabase connection errors

- Check URL format: `https://xxx.supabase.co` (no trailing slash)
- Verify anon key is correct (starts with `eyJ`)
- Check RLS policies are enabled

### AI provider errors

```bash
# Test Gemini connection
python -c "import google.generativeai as genai; genai.configure(api_key='YOUR_KEY'); print('OK')"

# Test OpenAI connection
python -c "import openai; client = openai.OpenAI(api_key='YOUR_KEY'); print('OK')"
```

### Dashboard shows "Pending Approval"

Run SQL to approve your account:

```sql
UPDATE profiles SET status='approved' WHERE email='your@email.com';
```

## 📖 Next Steps

1. **Approve Users** - Create admin panel at `/admin/users`
2. **Connect GitHub** - Setup GitHub OAuth for repo access
3. **Webhook Integration** - Auto-scan on PR creation
4. **Notification System** - Email/Slack alerts for critical findings
5. **Custom Rules** - Add company-specific security rules

## 💡 Tips

- **Start with Gemini** - Free tier, fast, good quality
- **Use GPT-4 for complex code** - Better reasoning, higher cost
- **Enable caching** - Reuse AI analysis for unchanged files
- **Set quotas wisely** - 10-50 scans/day per user
- **Review findings manually** - AI can have false positives

## 🤝 Contributing

1. Fork the repo
2. Create feature branch (`git checkout -b feature/amazing`)
3. Commit changes (`git commit -m 'Add amazing feature'`)
4. Push to branch (`git push origin feature/amazing`)
5. Open Pull Request

## 📄 License

MIT License - see LICENSE file

## 🔗 Links

- **Supabase Docs**: https://supabase.com/docs
- **Gemini API**: https://ai.google.dev/docs
- **OpenAI API**: https://platform.openai.com/docs
- **Next.js**: https://nextjs.org/docs

---

**Built with ❤️ using AI-first principles**

Questions? Open an issue on GitHub!
