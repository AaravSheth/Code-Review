# 🎯 START HERE - Complete Guide

## 📖 What You Have

A **fully functional AI code review system** with:
- ✅ Real AI analysis (Gemini/GPT)
- ✅ Modern web dashboard (Next.js + Supabase)
- ✅ Pull request reviews
- ✅ Security scanning
- ✅ Beautiful UI with dark mode

## 🚦 Current Status

### ✅ What's Working
- All code files created
- AI integration implemented
- Dashboard UI upgraded
- Login system ready
- Database schema ready
- API routes functional

### ⚠️ What You Need To Do
1. Setup Supabase (get credentials)
2. Get AI API key (Gemini or OpenAI)
3. Install dependencies
4. Configure environment files
5. Start dev server
6. Test locally
7. Deploy to Vercel

## 🎬 QUICKSTART (15 minutes)

### Step 1: Get Credentials (5 min)

#### A. Supabase Setup
1. Go to https://supabase.com/dashboard
2. Click "New Project" → Name it "codesentry-ai"
3. Wait 2 minutes for creation
4. Go to **SQL Editor** → Run the entire contents of `supabase/schema.sql`
5. Go to **Settings** → **API** → Copy these:
   ```
   Project URL: https://xxxxx.supabase.co
   anon public: eyJhbGci...
   service_role: eyJhbGci... (click Reveal)
   ```

#### B. AI API Key (2 min)
Choose ONE:
- **Gemini** (FREE): https://makersuite.google.com/app/apikey
- **OpenAI** (Paid): https://platform.openai.com/api-keys

#### C. Google OAuth (3 min)
1. https://console.cloud.google.com → Create/select project
2. APIs & Services → Credentials → Create OAuth Client ID
3. Add redirect: `https://YOUR-PROJECT.supabase.co/auth/v1/callback`
4. Copy Client ID & Secret
5. Paste into Supabase → Authentication → Providers → Google

### Step 2: Configure Environment (2 min)

```bash
cd /Users/ravib/Desktop/CodeReviewAgent/code-review-agent

# Create main config
cat > .env << 'EOF'
NEXT_PUBLIC_SUPABASE_URL=YOUR_SUPABASE_URL
NEXT_PUBLIC_SUPABASE_ANON_KEY=YOUR_ANON_KEY
SUPABASE_SERVICE_ROLE_KEY=YOUR_SERVICE_KEY
GOOGLE_API_KEY=YOUR_GEMINI_KEY
AI_PROVIDER=gemini
AI_MODEL=gemini-1.5-flash
NODE_ENV=development
EOF

# Create web config
cat > web/.env.local << 'EOF'
NEXT_PUBLIC_SUPABASE_URL=YOUR_SUPABASE_URL
NEXT_PUBLIC_SUPABASE_ANON_KEY=YOUR_ANON_KEY
NEXT_PUBLIC_API_URL=http://localhost:3000
NODE_ENV=development
EOF

# Edit files and replace placeholders
nano .env
nano web/.env.local
```

### Step 3: Install & Start (5 min)

```bash
# Install Python dependencies
pip install -e .

# Install web dependencies
cd web
npm install

# If you get ENOSPC error:
npm cache clean --force
npm install

# Start development server
npm run dev
```

**OR use the quick script:**
```bash
./start-dev.sh
```

### Step 4: Access & Test (3 min)

1. Open: http://localhost:3000
2. Should redirect to `/login`
3. Click "Sign in with Google"
4. After login, you'll see "Pending Admin Approval"

**Approve yourself:**
```sql
-- Run in Supabase SQL Editor:
UPDATE public.profiles 
SET role = 'admin', status = 'approved' 
WHERE email = 'your-email@gmail.com';
```

5. Refresh page → Dashboard should appear!

## 📂 Important Files

### Getting Started
- **`DEPLOYMENT_GUIDE.md`** ⭐ - Complete step-by-step deployment (START HERE!)
- **`VERIFY_SETUP.md`** ⭐ - Verification checklist for your setup
- `SETUP_NOW.md` - Detailed step-by-step setup
- `QUICK_REFERENCE.md` - Quick commands & tips
- `IMPLEMENTATION_COMPLETE.md` - What's implemented

### Configuration
- `.env` - Main config (Supabase + AI keys)
- `web/.env.local` - Web dashboard config
- `supabase/schema.sql` - Database schema (run in Supabase)

### Documentation
- `QUICKSTART.md` - Full guide with explanations
- `RUN_NOW.md` - Running the application

### Scripts
- `start-dev.sh` - Start development server
- `test-local.sh` - Test your setup
- `install.sh` - Install all dependencies

### Key Source Files
- `web/src/app/login/page.tsx` - **Login page**
- `web/src/app/dashboard/page.tsx` - **Dashboard** (main UI)
- `web/src/app/scans/[id]/page.tsx` - **Scan details**
- `src/codesentry/llm/ai_providers.py` - **AI integration**

## 🎨 UI Features

Your dashboard includes:
- **Modern gradient design** (blue/purple theme)
- **Stats cards** with animated icons
- **Recent scans table** with status badges
- **"New Scan" button** with modal
- **Scan details page** with findings
- **Download reports** (JSON, Markdown)
- **Dark mode support**
- **Responsive design** (mobile, tablet, desktop)

## 🔥 Testing Locally

### Test 1: Login Flow
```bash
# 1. Start server
./start-dev.sh

# 2. Open browser
# http://localhost:3000

# 3. Click "Sign in with Google"

# 4. Approve yourself in Supabase SQL Editor

# 5. Refresh → Should see dashboard
```

### Test 2: Create Scan
```bash
# 1. In dashboard, click "New Scan"
# 2. Enter: https://github.com/facebook/react
# 3. Click "Create Scan"
# 4. You'll get a scan ID
```

### Test 3: CLI Scan
```bash
# Set AI key
export GOOGLE_API_KEY=your-key

# Run scan
codesentry scan --url https://github.com/facebook/react

# View output
```

## 🚀 Deploy to Production

**⭐ See `DEPLOYMENT_GUIDE.md` for complete step-by-step instructions!**

Quick overview:

### 1. Push to GitHub

```bash
# Initialize git (if not already)
git init
git add .
git commit -m "Initial commit"

# Create repo on GitHub
# Then push:
git remote add origin https://github.com/YOUR-USERNAME/codesentry-ai.git
git branch -M main
git push -u origin main
```

### 2. Deploy to Vercel

1. Go to https://vercel.com/new
2. Import your GitHub repository
3. Configure:
   - **Framework**: Next.js
   - **Root Directory**: `web`
   - **Build Command**: `npm run build`
4. Add Environment Variables (see DEPLOYMENT_GUIDE.md)
5. Click "Deploy"
6. Wait 2-3 minutes
7. Done! Your app is live

### 3. Update OAuth

Add Vercel URL to Google OAuth redirect URIs (see DEPLOYMENT_GUIDE.md for details)

## 🐛 Common Issues

### "Old UI still showing"
```bash
cd web
rm -rf .next
npm run dev
# Then hard refresh: Cmd+Shift+R
```

### "Cannot find module" errors
```bash
cd web
rm -rf node_modules package-lock.json
npm install
```

### "Pending approval" stuck
```sql
UPDATE profiles SET status='approved' WHERE email='your@email.com';
```

### Login doesn't redirect
- Check `.env.local` file exists in `web/` folder
- Verify Supabase URL has no trailing slash
- Check Google OAuth redirect URI

## 📞 Need Help?

### Quick Checks
1. Browser console (F12) - Check for errors
2. Terminal output - Check for server errors
3. Supabase logs - Check database errors
4. `.env` files - Verify all keys are set

### Documentation
- `SETUP_NOW.md` - Detailed setup guide
- `QUICK_REFERENCE.md` - Commands & locations
- `IMPLEMENTATION_COMPLETE.md` - Feature list

### Test Your Setup
```bash
./test-local.sh
```

## ✅ Checklist

Before testing:
- [ ] Supabase project created
- [ ] Database schema loaded
- [ ] Supabase credentials copied
- [ ] Google OAuth configured
- [ ] AI API key obtained
- [ ] `.env` file created
- [ ] `web/.env.local` file created
- [ ] Dependencies installed (`npm install`)
- [ ] Server started (`npm run dev`)

After first login:
- [ ] Signed in with Google
- [ ] Approved yourself in SQL
- [ ] Dashboard visible
- [ ] Can click "New Scan"
- [ ] Stats cards showing

Ready to deploy:
- [ ] Local testing successful
- [ ] Code pushed to GitHub
- [ ] Vercel project created
- [ ] Environment variables added
- [ ] Deployment successful
- [ ] Google OAuth updated with Vercel URL

## 🎯 What's Next?

After everything works:

1. **Invite team members** - They sign in, you approve
2. **Scan repositories** - Test with real code
3. **Review findings** - Check AI analysis quality
4. **Customize prompts** - Edit AI behavior
5. **Add custom rules** - Create analyzers
6. **Set up webhooks** - Auto-scan on PR
7. **Monitor usage** - Track quotas and costs

## 💡 Pro Tips

1. **Use Gemini first** - It's free and fast
2. **Start with small repos** - Test before big scans
3. **Check Supabase dashboard** - Monitor database usage
4. **Hard refresh often** - Cmd+Shift+R to see changes
5. **Read console logs** - F12 for debugging
6. **Test in incognito** - To test login flow

---

## 🚀 READY TO START?

Run these commands right now:

```bash
# 1. Test your setup
./test-local.sh

# 2. Start the server
./start-dev.sh

# 3. Open browser
open http://localhost:3000
```

**That's it! You're ready to roll! 🎉**

Got issues? Check `QUICK_REFERENCE.md` for solutions!
