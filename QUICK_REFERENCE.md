# ⚡ QUICK REFERENCE - CodeSentinel AI

## 🎯 WHERE IS EVERYTHING?

### Login Page
```
http://localhost:3000/login
```

### Dashboard
```
http://localhost:3000/dashboard
```

### Scan Details
```
http://localhost:3000/scans/[scan-id]
```

## 🔑 CREDENTIALS YOU NEED

### Supabase (3 things)
```
URL:          https://xxxxx.supabase.co
Anon Key:     eyJhbGci... (long string)
Service Key:  eyJhbGci... (different long string)
```
**Where to get:** Supabase Dashboard → Settings → API

### AI API Key (pick one)
```
Gemini:  AIzaSy... 
OpenAI:  sk-...
```
**Where to get:**
- Gemini: https://makersuite.google.com/app/apikey
- OpenAI: https://platform.openai.com/api-keys

### Google OAuth (2 things)
```
Client ID:     xxxxx-xxxxx.apps.googleusercontent.com
Client Secret: GOCSPX-xxxxx
```
**Where to get:** https://console.cloud.google.com → Credentials

## 📁 FILES TO EDIT

### Main Config
```bash
.env                    # Python + Supabase + AI keys
web/.env.local          # Web dashboard config
```

### Database Schema
```bash
supabase/schema.sql     # Run this in Supabase SQL Editor
```

## 🚀 COMMANDS TO RUN

### First Time Setup
```bash
# 1. Install Python dependencies
pip install -e .

# 2. Install web dependencies
cd web && npm install && cd ..

# 3. Create config files
cp .env.example .env
cp web/.env.local.example web/.env.local

# 4. Edit configs (add your keys)
nano .env
nano web/.env.local
```

### Start Development
```bash
# Start web server
cd web
npm run dev

# Visit http://localhost:3000
```

### Test CLI
```bash
# Scan local directory
codesentry scan /path/to/code

# Scan GitHub repo
codesentry scan --url https://github.com/owner/repo

# Review pull request
codesentry review-pr owner/repo 123
```

### Clear Cache (if old UI shows)
```bash
cd web
rm -rf .next
npm run dev
```

## 🔧 SUPABASE SETUP CHECKLIST

- [ ] Create Supabase project
- [ ] Run `supabase/schema.sql` in SQL Editor
- [ ] Get URL, anon key, service key from Settings → API
- [ ] Enable Google provider in Authentication → Providers
- [ ] Add Google OAuth credentials
- [ ] Add redirect URI: `https://YOUR-PROJECT.supabase.co/auth/v1/callback`

## 🎨 WHERE IS THE UI?

### Login Page
```
web/src/app/login/page.tsx
```
**What it does:** Google sign-in button, beautiful gradient design

### Dashboard
```
web/src/app/dashboard/page.tsx
```
**What it does:** Stats, recent scans, "New Scan" button

### Scan Details
```
web/src/app/scans/[id]/page.tsx
```
**What it does:** View findings, download reports

### Navigation
```
web/src/components/Navigation.tsx
```
**What it does:** Top nav bar with links

## 🐛 TROUBLESHOOTING

### "Old UI still showing"
```bash
cd web
rm -rf .next
npm run dev
# Then hard refresh: Cmd+Shift+R (Mac) or Ctrl+Shift+R (Windows)
```

### "Module not found" errors
```bash
cd web
rm -rf node_modules package-lock.json
npm install
npm run dev
```

### "Pending Admin Approval" stuck
```sql
-- Run in Supabase SQL Editor:
UPDATE public.profiles 
SET role = 'admin', status = 'approved' 
WHERE email = 'your-email@gmail.com';
```

### Login redirect not working
Check these:
1. `web/.env.local` exists and has Supabase URL
2. Supabase URL has NO trailing slash
3. Google OAuth redirect URI is correct

### Can't see environment variables
```bash
# Check if .env exists
ls -la .env web/.env.local

# View contents (careful with secrets!)
cat .env
cat web/.env.local
```

## 📦 DEPLOYMENT CHECKLIST

### Vercel
- [ ] Push code to GitHub
- [ ] Create Vercel project
- [ ] Set root directory to `web`
- [ ] Add environment variables:
  - `NEXT_PUBLIC_SUPABASE_URL`
  - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
  - `NEXT_PUBLIC_API_URL` (your Vercel URL)
- [ ] Deploy
- [ ] Update Google OAuth redirect URI with Vercel URL

### Supabase
- [ ] Already deployed (nothing to do)
- [ ] Free tier is fine for testing
- [ ] Upgrade if you need more users/storage

## 🧪 TESTING WORKFLOW

1. **Sign in**
   - Go to http://localhost:3000
   - Should redirect to `/login`
   - Click "Sign in with Google"

2. **Get approved**
   - Run SQL to approve yourself
   - Refresh page
   - Should see dashboard

3. **Create scan**
   - Click "New Scan" button
   - Enter: `https://github.com/facebook/react`
   - Click "Create Scan"
   - Copy scan ID from alert

4. **Run CLI** (optional for now)
   ```bash
   export GOOGLE_API_KEY=your-key
   codesentry scan --url https://github.com/facebook/react
   ```

5. **View results**
   - Go back to dashboard
   - See scan in table (status: queued)
   - Click "View Details"

## 📊 WHAT EACH FILE DOES

```
web/
├── src/
│   ├── app/
│   │   ├── page.tsx              # Home (redirects)
│   │   ├── login/page.tsx        # ⭐ LOGIN PAGE
│   │   ├── dashboard/page.tsx    # ⭐ MAIN DASHBOARD
│   │   ├── scans/[id]/page.tsx   # ⭐ SCAN DETAILS
│   │   ├── auth/callback/        # OAuth callback
│   │   └── api/                  # API routes
│   │       ├── scan/route.ts     # Create scan
│   │       ├── scans/route.ts    # List scans
│   │       ├── scans/[id]/route.ts # Get scan
│   │       └── profile/route.ts  # User profile
│   ├── components/
│   │   └── Navigation.tsx        # Nav bar
│   ├── lib/
│   │   └── supabase.ts          # Supabase helpers
│   └── middleware.ts             # Auth middleware
├── .env.local                    # ⭐ WEB CONFIG
└── package.json                  # Dependencies

src/
├── codesentry/
│   ├── cli.py                    # CLI commands
│   ├── llm/
│   │   └── ai_providers.py       # ⭐ AI INTEGRATION
│   ├── analyzers/                # Code analyzers
│   └── review/
│       └── engine.py             # Scan engine

.env                               # ⭐ MAIN CONFIG
supabase/schema.sql               # ⭐ DATABASE SCHEMA
```

## 💡 QUICK TIPS

1. **Always use `npm run dev`** in the `web/` folder, not root
2. **Hard refresh** to see UI changes: Cmd+Shift+R
3. **Check browser console** (F12) for errors
4. **Supabase URL** should NOT have trailing slash
5. **AI keys** are optional - app works without them (just no AI analysis)
6. **Admin approval** is required - don't forget to run the SQL

## 🎯 PRIORITY ACTIONS

Right now, do these IN ORDER:

1. ✅ Create Supabase project
2. ✅ Run database schema
3. ✅ Get Supabase credentials
4. ✅ Create `.env` files
5. ✅ Run `npm install` in `web/`
6. ✅ Run `npm run dev`
7. ✅ Open http://localhost:3000
8. ✅ Sign in with Google
9. ✅ Approve yourself in SQL
10. ✅ Test dashboard

---

**Everything clear? Start with Step 1 above! 🚀**
