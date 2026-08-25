# ⚡ RUN IT NOW - Super Quick Guide

## ❗ ISSUE: Disk Space

Your system has low disk space which is preventing npm install. Here are solutions:

## 🔧 Solution 1: Free Up Space (FASTEST)

```bash
# Clear npm cache
npm cache clean --force

# Clear system cache (Mac)
sudo rm -rf ~/Library/Caches/*

# Check disk space
df -h

# You need at least 2GB free
```

## 🔧 Solution 2: Use Different Location

Install node_modules on a different drive:

```bash
cd /Users/ravib/Desktop/CodeReviewAgent/code-review-agent/web

# Create symlink to another drive
# Replace /Volumes/ExternalDrive with your external drive
mkdir -p /Volumes/ExternalDrive/node_modules
ln -s /Volumes/ExternalDrive/node_modules ./node_modules

npm install
```

## 🔧 Solution 3: Minimal Install (RECOMMENDED)

Install only what's needed to run:

```bash
cd /Users/ravib/Desktop/CodeReviewAgent/code-review-agent/web

# Install minimal dependencies
npm install --no-optional --legacy-peer-deps next react react-dom @supabase/auth-helpers-nextjs @supabase/supabase-js
```

## 🔧 Solution 4: Use Online IDE

If local disk is full, use:

1. **GitHub Codespaces** (Free 60 hours/month)
   - Push code to GitHub
   - Open in Codespaces
   - Install & run there

2. **Replit** (Free)
   - Import from GitHub
   - Auto-installs dependencies

3. **StackBlitz** (Free)
   - Import from GitHub
   - Runs in browser

## 🚀 Once Space Is Free

```bash
cd /Users/ravib/Desktop/CodeReviewAgent/code-review-agent

# Quick install & run
./INSTALL_FAST.sh

# OR Manual:
cd web
npm install --legacy-peer-deps
npm run dev
```

## 📋 What You'll See

When it works, you'll see:

```
   ▲ Next.js 15.1.6
   - Local:        http://localhost:3000
   - Network:      http://192.168.x.x:3000

 ✓ Ready in 2.3s
```

Then open: **http://localhost:3000**

## 🎯 Complete Setup Checklist

Even before running locally, you need:

### 1. Supabase Setup (REQUIRED)
```
✅ Create Supabase project
✅ Run supabase/schema.sql
✅ Get: URL, anon key, service key
✅ Enable Google Auth
```

### 2. Environment Files (REQUIRED)
```
✅ Create .env file
✅ Create web/.env.local file
✅ Add Supabase credentials
✅ Add AI API key (Gemini or OpenAI)
```

### 3. Google OAuth (REQUIRED for login)
```
✅ Create OAuth credentials in Google Cloud
✅ Add to Supabase Auth settings
```

## 📝 Quick Create .env Files

```bash
# Main .env
cat > .env << 'EOF'
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
SUPABASE_SERVICE_ROLE_KEY=your-service-key
GOOGLE_API_KEY=your-gemini-key
AI_PROVIDER=gemini
NODE_ENV=development
EOF

# Web .env.local
cat > web/.env.local << 'EOF'
NEXT_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
NEXT_PUBLIC_SUPABASE_ANON_KEY=your-anon-key
NEXT_PUBLIC_API_URL=http://localhost:3000
NODE_ENV=development
EOF
```

Then edit with your real keys:
```bash
nano .env
nano web/.env.local
```

## 🆘 If Still Stuck

### Option A: Deploy Directly to Vercel

Skip local development and go straight to production:

1. Push code to GitHub
2. Deploy to Vercel (free)
3. Test there instead

```bash
# Push to GitHub
git init
git add .
git commit -m "Initial commit"
git branch -M main
git remote add origin YOUR_GITHUB_URL
git push -u origin main

# Then deploy on Vercel:
# 1. Go to vercel.com/new
# 2. Import your repo
# 3. Set root directory to "web"
# 4. Add environment variables
# 5. Deploy
```

### Option B: Use Docker

If you have Docker:

```bash
cd web

# Create Dockerfile
cat > Dockerfile << 'EOF'
FROM node:20-alpine
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
EXPOSE 3000
CMD ["npm", "run", "dev"]
EOF

# Run
docker build -t codesentry-web .
docker run -p 3000:3000 --env-file .env.local codesentry-web
```

## 💡 Best Approach

Given your disk space issue:

1. **Free up 2GB of space** (delete unused apps, clear cache)
2. **Install dependencies**: `cd web && npm install --legacy-peer-deps`
3. **Start server**: `npm run dev`
4. **Open browser**: http://localhost:3000

OR

1. **Push to GitHub**
2. **Deploy to Vercel**
3. **Test in production**

## 📊 Disk Space Commands

```bash
# Check disk space
df -h

# Find large files
du -sh ~/* | sort -hr | head -10

# Clear common caches
rm -rf ~/.npm/_cacache
rm -rf ~/Library/Caches/*
rm -rf ~/.cache

# Clear Xcode if you have it
rm -rf ~/Library/Developer/Xcode/DerivedData
```

## ✅ Next Steps After Server Starts

1. Visit http://localhost:3000
2. Should redirect to /login
3. Click "Sign in with Google"
4. After login: "Pending Admin Approval"
5. Run SQL in Supabase:
   ```sql
   UPDATE profiles SET role='admin', status='approved' WHERE email='your@email.com';
   ```
6. Refresh → See dashboard!

---

**Priority: Free up disk space or use Vercel directly!**

All code is ready - just need space to install dependencies! 🚀
