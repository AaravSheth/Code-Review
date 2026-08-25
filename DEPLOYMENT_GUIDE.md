# CodeSentinel AI - Deployment Guide

Complete step-by-step instructions to deploy CodeSentinel AI to production with Supabase and Vercel.

## Table of Contents
1. [Supabase Setup](#supabase-setup)
2. [Google Cloud OAuth Setup](#google-cloud-oauth-setup)
3. [AI API Keys](#ai-api-keys)
4. [Environment Variables](#environment-variables)
5. [Vercel Deployment](#vercel-deployment)
6. [Post-Deployment Testing](#post-deployment-testing)
7. [Admin Setup](#admin-setup)

---

## Supabase Setup

### Step 1: Create Supabase Project

1. Go to [supabase.com](https://supabase.com)
2. Click "Start your project"
3. Sign in with GitHub or create account
4. Click "New Project"
5. Fill in details:
   - **Project name**: `codesentinel-ai` (or your choice)
   - **Password**: Generate a strong password (save this!)
   - **Region**: Choose closest to your users
6. Click "Create new project"
7. Wait for project to initialize (2-5 minutes)

### Step 2: Run Database Schema

Once your project is ready:

1. In Supabase dashboard, click **"SQL Editor"** (left sidebar)
2. Click **"New Query"**
3. Copy the entire contents of `supabase/schema.sql` from this repository
4. Paste it into the SQL editor
5. Click **"Run"** (or Cmd+Enter)
6. Wait for success message

### Step 3: Get Supabase Credentials

1. Go to **Settings** → **API** (left sidebar)
2. Under "Project API keys":
   - Copy **Project URL** (looks like `https://xxxxx.supabase.co`)
   - Copy **Anon Public key** (starts with `eyJ...`)
   - Copy **Service Role Secret** (starts with `eyJ...`, keep this private!)

Save these values - you'll need them for environment variables.

### Step 4: Enable Google OAuth in Supabase

1. Go to **Authentication** → **Providers** (left sidebar)
2. Click on "Google"
3. Enable the toggle
4. You'll see: "Google OAuth is not configured"
5. You need Google Cloud credentials (see next section)
6. Once you have Google OAuth credentials, fill them in here

---

## Google Cloud OAuth Setup

### Step 1: Create Google Cloud Project

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Sign in with your Google account
3. At the top, click the project dropdown
4. Click **"NEW PROJECT"**
5. Enter name: `CodeSentinel AI`
6. Click **"CREATE"**
7. Wait for project creation

### Step 2: Enable Google+ API

1. In Google Cloud console, go to **APIs & Services** → **Library**
2. Search for "Google+ API"
3. Click it and click **"ENABLE"**

### Step 3: Create OAuth 2.0 Credentials

1. Go to **APIs & Services** → **Credentials**
2. Click **"+ CREATE CREDENTIALS"** → **"OAuth client ID"**
3. You might see: "To create an OAuth client ID, you must first create an OAuth consent screen"
   - Click **"CREATE CONSENT SCREEN"**
   - Choose **"External"**
   - Click **"CREATE"**

### Step 4: Set Up OAuth Consent Screen

1. Fill in basic info:
   - **App name**: `CodeSentinel AI`
   - **User support email**: Your email
   - **Developer contact**: Your email
2. Click **"SAVE AND CONTINUE"**
3. **Scopes**: Click **"ADD OR REMOVE SCOPES"**
   - Add: `email`, `profile`, `openid`
   - Click **"UPDATE"**
4. Click **"SAVE AND CONTINUE"**
5. **Test users**: Add your email for testing
6. Click **"SAVE AND CONTINUE"**
7. Review and click **"BACK TO DASHBOARD"**

### Step 5: Create OAuth Client ID

1. Go back to **Credentials** page
2. Click **"+ CREATE CREDENTIALS"** → **"OAuth client ID"**
3. Choose **"Web application"**
4. Fill in:
   - **Name**: `CodeSentinel AI Web`
5. Under **Authorized JavaScript origins**, add:
   - `http://localhost:3000` (for local testing)
   - `https://<YOUR-VERCEL-DOMAIN>` (after Vercel deployment)
6. Under **Authorized redirect URIs**, add:
   - `http://localhost:3000/auth/callback` (local)
   - `https://<YOUR-SUPABASE-PROJECT>.supabase.co/auth/v1/callback`
   - `https://<YOUR-VERCEL-DOMAIN>/auth/callback` (Vercel)
7. Click **"CREATE"**
8. Copy **Client ID** and **Client Secret** (you'll need these!)

### Step 6: Add Google OAuth to Supabase

1. Go to Supabase: **Authentication** → **Providers** → **Google**
2. Enable toggle
3. Paste your Google OAuth:
   - **Client ID**: From Google Cloud
   - **Client secret**: From Google Cloud
4. Click **"Save"**

---

## AI API Keys

Choose one or more AI providers for code review analysis.

### Option A: Google Gemini (Recommended - Free)

1. Go to [makersuite.google.com/app/apikey](https://makersuite.google.com/app/apikey)
2. Click **"Get API Key"** → **"Create API Key"**
3. Copy your API key
4. Save for environment variables as `GOOGLE_API_KEY`

**Note**: Free tier includes:
- 60 queries per minute
- 2 requests per second
- Generous daily limits

### Option B: OpenAI (Paid)

1. Go to [platform.openai.com/api-keys](https://platform.openai.com/api-keys)
2. Sign in
3. Click **"Create new secret key"**
4. Copy the key
5. Save for environment variables as `OPENAI_API_KEY`

**Cost**: ~$0.001-0.01 per scan depending on code size

### Option C: Anthropic Claude (Paid)

1. Go to [console.anthropic.com](https://console.anthropic.com)
2. Sign in
3. Go to API Keys
4. Click **"Generate Key"**
5. Copy the key
6. Save for environment variables as `ANTHROPIC_API_KEY`

---

## Environment Variables

### For Local Testing

Create `.env.local` in the `web/` directory:

```bash
# Supabase
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key-here
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key-here

# AI Provider (choose one)
AI_PROVIDER=gemini
GOOGLE_API_KEY=your-google-api-key
# OR:
# AI_PROVIDER=openai
# OPENAI_API_KEY=your-openai-key

# AI Configuration
AI_MODEL=gemini-1.5-flash  # or gpt-4-turbo-preview, claude-3-sonnet-20240229
AI_TEMPERATURE=0.3
AI_MAX_TOKENS=4096
```

### For Vercel Deployment

1. Go to [vercel.com/dashboard](https://vercel.com/dashboard)
2. Click your project
3. Go to **Settings** → **Environment Variables**
4. Add each variable:

```
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-role-key
AI_PROVIDER=gemini
GOOGLE_API_KEY=your-google-api-key
AI_MODEL=gemini-1.5-flash
AI_TEMPERATURE=0.3
AI_MAX_TOKENS=4096
```

Apply to all environments (Production, Preview, Development).

---

## Vercel Deployment

### Step 1: Push Code to GitHub

```bash
cd code-review-agent
git push origin main
```

### Step 2: Deploy to Vercel

1. Go to [vercel.com](https://vercel.com)
2. Sign in with GitHub
3. Click **"Add New..."** → **"Project"**
4. Find your GitHub repository
5. Click **"Import"**
6. Configure project:
   - **Root Directory**: `code-review-agent/web`
   - **Framework**: Next.js (auto-detected)
   - **Build Command**: `npm run build`
   - **Output Directory**: `.next`
7. Click **"Environment Variables"**
8. Add all variables from [Environment Variables](#environment-variables) section
9. Click **"Deploy"**
10. Wait for deployment (2-5 minutes)
11. Get your Vercel domain (looks like `your-project.vercel.app`)

### Step 3: Update OAuth Redirect URIs

1. Go back to Google Cloud Console
2. **Credentials** → Click your OAuth app
3. Under **Authorized redirect URIs**, add:
   - `https://your-project.vercel.app/auth/callback`
4. Click **"SAVE"**

### Step 4: Update Supabase OAuth

1. Go to Supabase: **Authentication** → **Providers** → **Google**
2. Make sure credentials are saved
3. Update your Vercel environment with Google credentials if different

---

## Post-Deployment Testing

### Step 1: Test Login

1. Go to your Vercel deployment URL: `https://your-project.vercel.app`
2. Click **"Sign in with Google"**
3. Sign in with your Google account
4. You should see: **"Pending Admin Approval"** message

### Step 2: Approve First User (Admin Setup)

Since you're the first user, you need to manually approve yourself:

1. Go to [supabase.com](https://supabase.com) → Your project
2. Click **"SQL Editor"** → **"New Query"**
3. Run:

```sql
-- Approve your user as admin
UPDATE public.profiles
SET 
  role = 'admin',
  status = 'approved',
  approved_at = NOW(),
  approved_by = user_id
WHERE email = 'your-email@example.com';
```

4. Click **"Run"**

### Step 3: Login Again

1. Go back to your app
2. Sign out (if needed)
3. Sign in again with Google
4. You should now see the **Dashboard**!

### Step 4: Test Dashboard Features

✅ Check stats are displaying
✅ Try creating a new scan
✅ Try navigating between pages

---

## Optional: CLI Setup

To use the CLI for local scanning:

```bash
cd code-review-agent

# Install Python dependencies
python -m pip install -e .

# Configure CLI with your API keys
export AI_PROVIDER=gemini
export GOOGLE_API_KEY=your-key
export SUPABASE_URL=your-url
export SUPABASE_KEY=your-key

# Test CLI
codesentry scan --help
```

---

## Troubleshooting

### "OAuth configuration not found"
- Make sure you added Google OAuth credentials to Supabase
- Check that Google Client ID and Secret are correct

### "Pending Admin Approval" stuck
- Run the SQL approval query from Step 2 of Post-Deployment Testing
- Make sure your email matches exactly

### No findings showing
- Check AI_PROVIDER and API key are set correctly
- Try running CLI: `codesentry scan --url https://github.com/owner/repo`

### Builds failing on Vercel
- Make sure root directory is `code-review-agent/web`
- Check that all environment variables are set
- Review build logs in Vercel dashboard

---

## Next Steps

1. ✅ Supabase project created
2. ✅ Google OAuth configured
3. ✅ AI API key set up
4. ✅ Vercel deployment live
5. 🎯 Approve users in admin dashboard
6. 🎯 Users can now create scans
7. 🎯 CLI tool performs code reviews
8. 🎯 Results display in dashboard

For questions, see `START_HERE.md` and `QUICK_REFERENCE.md`.
