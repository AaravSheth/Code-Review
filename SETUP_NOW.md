# 🚀 SETUP RIGHT NOW - Step by Step

Follow these exact steps to get everything running locally!

## STEP 1: Setup Supabase (5 minutes)

### 1.1 Create Supabase Project

1. Go to https://supabase.com/dashboard
2. Click "New Project"
3. Enter:
   - Name: `codesentry-ai`
   - Database Password: (choose strong password)
   - Region: (closest to you)
4. Wait 2-3 minutes for project creation

### 1.2 Run Database Schema

1. In Supabase Dashboard, go to **SQL Editor** (left sidebar)
2. Click "New Query"
3. Copy ALL content from `supabase/schema.sql`
4. Paste into query editor
5. Click "Run" (or press Cmd/Ctrl + Enter)
6. You should see "Success. No rows returned"

### 1.3 Get Supabase Credentials

1. Go to **Project Settings** → **API** (gear icon, left sidebar)
2. Copy these values:

```
Project URL: https://xxxxxxxxxxxxx.supabase.co
anon public key: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey...
service_role key: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey... (click "Reveal")
```

### 1.4 Enable Google Auth

1. Go to **Authentication** → **Providers** (shield icon, left sidebar)
2. Find **Google** in the list
3. Click toggle to enable
4. You need Google OAuth credentials:

**Get Google OAuth Credentials:**
1. Go to https://console.cloud.google.com
2. Create new project or select existing
3. Go to "APIs & Services" → "Credentials"
4. Click "Create Credentials" → "OAuth client ID"
5. Choose "Web application"
6. Add authorized redirect URI:
   ```
   https://YOUR-PROJECT-REF.supabase.co/auth/v1/callback
   ```
   Replace YOUR-PROJECT-REF with your actual Supabase project reference
7. Copy Client ID and Client Secret
8. Paste into Supabase Google provider settings
9. Click "Save"

## STEP 2: Get AI API Key (2 minutes)

### Option A: Google Gemini (FREE, RECOMMENDED)

1. Go to https://makersuite.google.com/app/apikey
2. Click "Create API Key"
3. Copy the key (starts with `AIza...`)

### Option B: OpenAI GPT (Paid)

1. Go to https://platform.openai.com/api-keys
2. Click "Create new secret key"
3. Copy the key (starts with `sk-...`)

## STEP 3: Configure Environment Files

### 3.1 Create Main .env File

```bash
cd /Users/ravib/Desktop/CodeReviewAgent/code-review-agent

# Create .env file
cat > .env << 'EOF'
# Supabase
NEXT_PUBLIC_SUPABASE_URL=https://xxxxxxxxxxxxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey...
SUPABASE_SERVICE_ROLE_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey...

# AI Provider (choose one)
GOOGLE_API_KEY=AIzaSyxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
# OPENAI_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx

# AI Configuration
AI_PROVIDER=gemini
AI_MODEL=gemini-1.5-flash
AI_TEMPERATURE=0.3
AI_MAX_TOKENS=4096

# Application
NODE_ENV=development
DEBUG=true
EOF

# Now edit with your actual keys
nano .env
```

**Replace:**
- `xxxxxxxxxxxxx.supabase.co` → Your Supabase URL
- `eyJhbGciOiJIUzI1...` → Your anon key
- `eyJhbGciOiJIUzI1...` → Your service role key
- `AIzaSyxxxxxxxxx` → Your Gemini API key

### 3.2 Create Web .env.local File

```bash
cd web

cat > .env.local << 'EOF'
NEXT_PUBLIC_SUPABASE_URL=https://xxxxxxxxxxxxx.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.ey...
NEXT_PUBLIC_API_URL=http://localhost:3000
NODE_ENV=development
EOF

# Edit with your keys
nano .env.local

cd ..
```

## STEP 4: Install Dependencies

```bash
# Install Python dependencies
pip install -e .

# If you get errors, try:
pip install --upgrade pip
pip install -e .

# Install web dependencies
cd web
npm install

# If you get ENOSPC error:
npm cache clean --force
npm install

cd ..
```

## STEP 5: Start Development Server

```bash
cd web
npm run dev
```

You should see:
```
   ▲ Next.js 15.1.6
   - Local:        http://localhost:3000
   - Network:      http://192.168.x.x:3000

 ✓ Ready in 2.3s
```

## STEP 6: Test Login

1. Open browser: http://localhost:3000
2. You should see login page
3. Click "Sign in with Google"
4. Choose your Google account
5. You'll be redirected back to dashboard

**You'll see "Pending Admin Approval" message** - This is correct!

## STEP 7: Promote Yourself to Admin

1. Go back to Supabase Dashboard
2. Go to **SQL Editor**
3. Run this query (replace with YOUR email):

```sql
UPDATE public.profiles
SET role = 'admin', status = 'approved'
WHERE email = 'your-email@gmail.com';
```

4. Refresh your browser
5. You should now see the full dashboard!

## STEP 8: Test the Dashboard

You should now see:
- ✅ Stats cards (Total Scans, Findings, Quota)
- ✅ "New Scan" button
- ✅ Recent Scans table
- ✅ Navigation menu

Try clicking "New Scan" button!

## STEP 9: Test CLI Scan (Local)

```bash
# Scan a local directory
codesentry scan /path/to/your/code

# Example: Scan the current project
codesentry scan src/

# With AI analysis
export GOOGLE_API_KEY=your-key-here
codesentry scan src/ --format markdown
```

## TROUBLESHOOTING

### Issue: "Module not found" errors in browser

**Solution:** Hard refresh the page
```
- Chrome/Firefox: Ctrl+Shift+R (Windows) or Cmd+Shift+R (Mac)
- Safari: Cmd+Option+R
```

### Issue: "Cannot find module '@supabase/auth-helpers-nextjs'"

**Solution:**
```bash
cd web
rm -rf node_modules package-lock.json
npm install
npm run dev
```

### Issue: Login page doesn't redirect

**Solution:** Check these:
1. Supabase URL has no trailing slash
2. Google OAuth redirect URI is correct
3. `.env.local` file exists in `web/` folder

### Issue: "Pending Admin Approval" won't go away

**Solution:** Check SQL query:
```sql
-- Check your status
SELECT email, role, status FROM public.profiles;

-- If not approved, run:
UPDATE public.profiles SET status = 'approved' WHERE email = 'your@email.com';
```

### Issue: Old UI still showing

**Solution:**
```bash
# Clear Next.js cache
cd web
rm -rf .next
npm run dev
```

### Issue: Can't see login page

**Solution:** Check these URLs:
- Login: http://localhost:3000/login
- Dashboard: http://localhost:3000/dashboard
- Home: http://localhost:3000 (should redirect)

## DEPLOYMENT TO VERCEL

Once local testing works:

### 1. Push to GitHub

```bash
cd /Users/ravib/Desktop/CodeReviewAgent/code-review-agent

# Initialize git (if not already)
git init
git add .
git commit -m "Initial commit - CodeSentinel AI"

# Create GitHub repo at github.com/new
# Then push:
git remote add origin https://github.com/YOUR-USERNAME/codesentry-ai.git
git branch -M main
git push -u origin main
```

### 2. Deploy to Vercel

1. Go to https://vercel.com
2. Click "New Project"
3. Import your GitHub repository
4. Configure:
   - Framework Preset: Next.js
   - Root Directory: `web`
   - Build Command: `npm run build`
   - Output Directory: `.next`
5. Add Environment Variables:
   ```
   NEXT_PUBLIC_SUPABASE_URL=https://xxxxxxxxxxxxx.supabase.co
   NEXT_PUBLIC_SUPABASE_ANON_KEY=eyJhbGci...
   NEXT_PUBLIC_API_URL=https://your-project.vercel.app
   ```
6. Click "Deploy"
7. Wait 2-3 minutes
8. Your app is live!

### 3. Update Google OAuth

Add Vercel URL to Google OAuth:
```
https://your-project.vercel.app/auth/callback
```

And update Supabase redirect URL.

## WHAT TO TEST

### ✅ Authentication Flow
1. Sign in with Google
2. Get admin approval
3. See dashboard

### ✅ Create Scan
1. Click "New Scan"
2. Enter repo URL: `https://github.com/facebook/react`
3. Click "Create Scan"
4. Copy scan ID

### ✅ CLI Scan
```bash
export GOOGLE_API_KEY=your-key
codesentry scan --url https://github.com/facebook/react
```

### ✅ View Results
1. Go back to dashboard
2. See scan in "Recent Scans"
3. Click "View Details"
4. See findings

### ✅ Download Report
1. On scan details page
2. Click "Download JSON" or "Download Markdown"

## NEXT STEPS

After everything works locally:

1. **Deploy to Vercel** (follow steps above)
2. **Invite team members** - They sign in and you approve them
3. **Set up GitHub MCP** - For private repo access
4. **Customize AI prompts** - Edit `src/codesentry/llm/prompts.py`
5. **Add custom rules** - Create analyzers in `src/codesentry/analyzers/`

## SUPPORT

If you're stuck:
1. Check browser console (F12) for errors
2. Check terminal output for errors
3. Verify all environment variables are set
4. Try hard refresh (Cmd+Shift+R)
5. Check Supabase logs in dashboard

---

**Ready? Start with STEP 1!** 🚀
