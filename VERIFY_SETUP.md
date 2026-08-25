# CodeSentinel AI - Verify Setup Checklist

Complete this checklist to ensure your deployment is working correctly.

## Pre-Deployment: Local Testing

### ✅ Check 1: Node.js and Python

```bash
# Check Node version (need 20+)
node --version

# Check Python version (need 3.10+)
python --version

# Check npm
npm --version
```

**Expected**: All three installed with correct versions.

---

### ✅ Check 2: Install Dependencies

```bash
# Install web dependencies
cd code-review-agent/web
npm install --legacy-peer-deps

# Install Python backend
cd ../
python -m pip install -e .
```

**Expected**: No errors, dependencies installed.

---

### ✅ Check 3: Build Next.js App

```bash
cd code-review-agent/web
npm run build
```

**Expected**: 
```
✓ Compiled successfully
```

No TypeScript errors.

---

### ✅ Check 4: Environment File

```bash
cd code-review-agent/web
ls -la .env.local
```

**Expected**: File exists and contains:
- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_ANON_KEY`
- `AI_PROVIDER`
- `GOOGLE_API_KEY` (or other AI provider key)

---

### ✅ Check 5: Run Dev Server

```bash
cd code-review-agent/web
npm run dev
```

**Expected**: 
```
  ▲ Next.js 15.1.6
  - Local:        http://localhost:3000
```

Server running without errors.

---

### ✅ Check 6: Access Login Page

1. Open browser: `http://localhost:3000`
2. You should see: **CodeSentinel AI Login Page**
3. There should be a **"Sign in with Google"** button

**Expected**: Login page loads with Google button visible.

---

## Supabase Verification

### ✅ Check 7: Database Schema

1. Go to [supabase.com](https://supabase.com) → Your project
2. Click **"SQL Editor"** → **"New Query"**
3. Run:

```sql
SELECT table_name 
FROM information_schema.tables 
WHERE table_schema = 'public'
ORDER BY table_name;
```

**Expected** tables:
- `audit_logs`
- `findings`
- `profiles`
- `scans`

---

### ✅ Check 8: RLS Policies

1. Go to **Table Editor** (left sidebar)
2. Click **"profiles"** table
3. Click **"RLS"** button (top right)

**Expected**: Policies are enabled (RLS toggle is ON)

Repeat for: `scans`, `findings`, `audit_logs`

---

### ✅ Check 9: Test Database Connection

1. Go to **SQL Editor** → **"New Query"**
2. Run:

```sql
SELECT COUNT(*) as total_profiles 
FROM public.profiles;
```

**Expected**: Query executes successfully, returns `{ total_profiles: 0 }` or higher.

---

## Google OAuth Verification

### ✅ Check 10: Google Cloud Project

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Go to **APIs & Services** → **Credentials**
3. Look for your OAuth 2.0 Client ID

**Expected**: 
- Project exists
- OAuth client ID created
- Client ID and Secret visible

---

### ✅ Check 11: Google API Enabled

1. In Google Cloud console → **APIs & Services** → **Library**
2. Search "Google+ API"
3. Click it

**Expected**: Shows "API is enabled" with a checkmark

---

### ✅ Check 12: Supabase OAuth Configuration

1. Go to [supabase.com](https://supabase.com) → Your project
2. Click **"Authentication"** → **"Providers"** → **"Google"**

**Expected**: 
- Toggle is ON
- Client ID and Client Secret are filled in
- Status shows "Configured"

---

## AI Provider Verification

### ✅ Check 13: API Key Access

For Gemini:
```bash
curl -s "https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key=$GOOGLE_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"contents": [{"parts": [{"text": "test"}]}]}' | head -20
```

**Expected**: JSON response (not an error).

---

## Integration Testing: Local Login Flow

### ✅ Check 14: Google Sign-In Flow

1. Keep dev server running: `npm run dev`
2. Open `http://localhost:3000`
3. Click **"Sign in with Google"**
4. Sign in with your Google account
5. Authorize the app

**Expected**: 
- Redirected to `/dashboard`
- See message: **"Pending Admin Approval"**
- NOT any error messages

---

### ✅ Check 15: Approve User

1. Go to [supabase.com](https://supabase.com) → Your project
2. **SQL Editor** → **"New Query"**
3. Run:

```sql
-- Replace with your actual email
UPDATE public.profiles
SET 
  role = 'admin',
  status = 'approved',
  approved_at = NOW(),
  approved_by = user_id
WHERE email = 'your-email@gmail.com';

-- Verify
SELECT email, status, role FROM public.profiles;
```

**Expected**: One row shows your email with `status: approved` and `role: admin`

---

### ✅ Check 16: Dashboard Access

1. Refresh `http://localhost:3000` (or sign in again)
2. You should see: **Dashboard page with stats**

**Expected**: 
- Dashboard shows: Total Scans, Total Findings, Quota Remaining
- Button: **"New Scan"**
- Table: **"Recent Scans"** (empty initially)

---

## Vercel Deployment Verification

### ✅ Check 17: Code Pushed to GitHub

```bash
cd code-review-agent
git log -1 --oneline
```

**Expected**: Recent commits visible, no uncommitted changes.

---

### ✅ Check 18: Vercel Project Created

1. Go to [vercel.com/dashboard](https://vercel.com/dashboard)
2. Find your project

**Expected**: Project listed and deployed.

---

### ✅ Check 19: Environment Variables Set

1. Click your Vercel project
2. Go to **Settings** → **Environment Variables**

**Expected**: All required variables are set:
- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_ANON_KEY`
- `AI_PROVIDER`
- `GOOGLE_API_KEY`

---

### ✅ Check 20: Vercel Build Status

1. Go to **Deployments** tab
2. Look at latest deployment

**Expected**: 
- Status: **"Ready"** (green)
- Build time: ~3-5 minutes
- No error messages

If failed, click deployment to see build logs.

---

### ✅ Check 21: Production Login Flow

1. Go to your Vercel URL: `https://your-project.vercel.app`
2. Click **"Sign in with Google"**
3. Complete sign-in

**Expected**: Same as local (approved users see dashboard).

---

## CLI Testing (Optional)

### ✅ Check 22: CLI Installation

```bash
cd code-review-agent
python -m codesentry.cli --help
```

**Expected**: Shows help text with available commands.

---

### ✅ Check 23: CLI Scan Test

```bash
# Set your API keys
export AI_PROVIDER=gemini
export GOOGLE_API_KEY=your-key

# Test on a small repo
codesentry scan --url https://github.com/torvalds/linux --limit-files 2
```

**Expected**: 
- Scans repository
- Shows findings
- Completes without errors

---

## Performance Checks

### ✅ Check 24: Page Load Speed

1. Go to your Vercel URL
2. Open DevTools (F12) → Network tab
3. Refresh page

**Expected**: 
- Page load < 3 seconds
- No failed requests (red)
- All assets loaded

---

### ✅ Check 25: API Response Time

1. Open DevTools → Network tab
2. Click "New Scan" button, create a scan
3. Watch network requests

**Expected**: 
- `/api/scan` responds < 1 second
- Status 200 or 201 (success)

---

## Summary Checklist

- [ ] Node.js & Python installed
- [ ] Dependencies installed
- [ ] Build successful
- [ ] Dev server running
- [ ] Login page loads
- [ ] Database schema created
- [ ] RLS enabled
- [ ] Google OAuth configured
- [ ] AI API key working
- [ ] Local login works
- [ ] Dashboard accessible after approval
- [ ] Vercel deployment ready
- [ ] Production login works
- [ ] CLI working (optional)

---

## Troubleshooting Issues

### Page shows blank or "Loading..."
- Check browser console (F12) for errors
- Check Supabase connection in `.env.local`
- Check Vercel build logs

### "Unauthorized" when accessing dashboard
- Make sure you approved your user in SQL
- Check email matches exactly
- Clear browser cookies and try again

### API requests failing with 500 error
- Check AI_PROVIDER and API key are set
- Check Supabase credentials
- Check RLS policies are enabled

### Build failing on Vercel
- Check root directory is `code-review-agent/web`
- Check all environment variables are set
- Check Node.js version is 20+

### "OAuth configuration not found"
- Make sure Google credentials are in Supabase
- Wait 5 minutes for Supabase to sync
- Try clearing browser cache

---

## Ready for Production? ✅

If all checks pass:
1. Your app is deployed and working
2. Users can sign in with Google
3. Admin approval system is active
4. AI code review is integrated
5. You're ready to invite users!

See `QUICK_REFERENCE.md` for common operations.
