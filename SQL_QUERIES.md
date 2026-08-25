# SQL Queries for CodeSentinel AI Setup

## 1️⃣ Initial Setup: Load Database Schema

Run this FIRST in Supabase SQL Editor:

Copy the entire contents of `supabase/schema.sql` and paste it into the SQL Editor, then click "Run".

---

## 2️⃣ Approve Your Admin User

After you sign in for the first time and see "Pending Admin Approval", run this query:

```sql
UPDATE public.profiles
SET 
    role = 'admin',
    status = 'approved',
    approved_at = NOW(),
    approved_by = user_id
WHERE email = 'ravihbhatt05@gmail.com';
```

Then refresh the page - you should see the dashboard!

---

## 3️⃣ View All Users (Admin Only)

Check all registered users:

```sql
SELECT 
    email,
    full_name,
    role,
    status,
    created_at,
    scan_quota_per_day,
    scans_used_today
FROM public.profiles
ORDER BY created_at DESC;
```

---

## 4️⃣ Approve Other Users (Admin Only)

Once another user signs up, approve them:

```sql
UPDATE public.profiles
SET 
    role = 'user',
    status = 'approved',
    approved_at = NOW(),
    approved_by = (SELECT user_id FROM public.profiles WHERE email = 'ravihbhatt05@gmail.com' LIMIT 1)
WHERE email = 'new-user@example.com';
```

---

## 5️⃣ Suspend a User (Admin Only)

```sql
UPDATE public.profiles
SET status = 'suspended'
WHERE email = 'user-to-suspend@example.com';
```

---

## 6️⃣ Reset User Quota

Reset a user's daily scan quota:

```sql
UPDATE public.profiles
SET 
    scans_used_today = 0,
    quota_reset_at = CURRENT_DATE
WHERE email = 'user@example.com';
```

---

## 7️⃣ View All Scans

```sql
SELECT 
    s.id,
    p.email,
    s.repository_url,
    s.status,
    s.findings_count,
    s.critical_count,
    s.created_at
FROM public.scans s
JOIN public.profiles p ON s.user_id = p.user_id
ORDER BY s.created_at DESC;
```

---

## 8️⃣ View Findings from a Specific Scan

```sql
SELECT 
    f.id,
    f.severity,
    f.category,
    f.title,
    f.file_path,
    f.line_start,
    f.status
FROM public.findings f
WHERE f.scan_id = 'SCAN_ID_HERE'
ORDER BY f.severity DESC;
```

---

## 9️⃣ View Audit Logs (Admin Only)

```sql
SELECT 
    user_id,
    action,
    resource_type,
    resource_id,
    details,
    created_at
FROM public.audit_logs
ORDER BY created_at DESC
LIMIT 50;
```

---

## 🔟 Increase User's Daily Quota

```sql
UPDATE public.profiles
SET scan_quota_per_day = 20
WHERE email = 'power-user@example.com';
```

---

## Usage Tips

### In Supabase SQL Editor:
1. Go to your project
2. Click **"SQL Editor"** (left sidebar)
3. Click **"New Query"**
4. Paste one of the queries above
5. Click **"Run"** (or Cmd+Enter)
6. View results below

### Common Queries:

**Check your own profile:**
```sql
SELECT * FROM public.profiles WHERE email = 'ravihbhatt05@gmail.com';
```

**Count total users:**
```sql
SELECT COUNT(*) as total_users FROM public.profiles;
```

**Count approved vs pending users:**
```sql
SELECT 
    status,
    COUNT(*) as count
FROM public.profiles
GROUP BY status;
```

**Test database connection:**
```sql
SELECT NOW() as current_time, 'Connection successful!' as status;
```

---

## First-Time Setup Steps

1. ✅ Create Supabase project
2. ✅ Run entire `supabase/schema.sql` (all tables & functions)
3. ✅ Sign in to your app at `http://localhost:3000`
4. ✅ Run query #2 to approve yourself as admin
5. ✅ Refresh app - see dashboard!
6. ✅ Other users sign up and you approve them with query #4

---

## Your Admin Email

**Email:** `ravihbhatt05@gmail.com`

Use this in all queries where you need to filter by your email.

