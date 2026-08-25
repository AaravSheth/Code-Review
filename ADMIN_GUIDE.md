# CodeSentinel AI - Admin Guide

Complete guide for administrators to manage users, scans, and the system.

## Quick Start for Admins

Your admin email: **`ravihbhatt05@gmail.com`**

### First-Time Admin Setup (5 minutes)

1. **Sign in** at `http://localhost:3000` or `https://your-domain.vercel.app`
2. You'll see: "Pending Admin Approval"
3. Go to [Supabase SQL Editor](https://supabase.com) → Your Project
4. **Run this query:**

```sql
UPDATE public.profiles
SET 
    role = 'admin',
    status = 'approved',
    approved_at = NOW(),
    approved_by = user_id
WHERE email = 'ravihbhatt05@gmail.com';
```

5. **Refresh the app** - you should now see the Dashboard! ✅

---

## Admin Dashboard (Coming Soon)

An admin dashboard page will show:
- List of all users (pending, approved, suspended)
- One-click approval buttons
- Usage statistics
- Scan history
- System health

For now, use SQL queries to manage users (see below).

---

## Managing Users

### View All Users

```sql
SELECT 
    user_id,
    email,
    full_name,
    role,
    status,
    created_at,
    scan_quota_per_day,
    scans_used_today,
    approved_at
FROM public.profiles
ORDER BY created_at DESC;
```

**Columns:**
- `user_id` - Unique identifier
- `email` - User's email
- `role` - 'admin' or 'user'
- `status` - 'pending', 'approved', or 'suspended'
- `scan_quota_per_day` - Daily scan limit (default: 10)
- `scans_used_today` - Scans used in current day

---

### Approve a User

When a user signs up, they need your approval to use the app.

```sql
UPDATE public.profiles
SET 
    role = 'user',
    status = 'approved',
    approved_at = NOW(),
    approved_by = (
        SELECT user_id FROM public.profiles 
        WHERE email = 'ravihbhatt05@gmail.com' LIMIT 1
    )
WHERE email = 'new-user@example.com';
```

Replace `'new-user@example.com'` with the actual email to approve.

**What happens next:**
- User gets email confirmation (optional)
- Next time they refresh, they see the dashboard
- They can create scans immediately

---

### Suspend a User

```sql
UPDATE public.profiles
SET status = 'suspended'
WHERE email = 'user-to-suspend@example.com';
```

**Suspended users:**
- Can still log in
- See "Account Suspended" message
- Cannot create new scans
- Cannot see their scan history

---

### Promote User to Admin

```sql
UPDATE public.profiles
SET role = 'admin'
WHERE email = 'user@example.com';
```

**Admins can:**
- Approve/suspend users
- View all scans and findings
- See audit logs
- Access admin dashboard (when ready)

---

### Reset User's Daily Quota

Manually reset a user's scan count (normally resets at midnight):

```sql
UPDATE public.profiles
SET 
    scans_used_today = 0,
    quota_reset_at = CURRENT_DATE
WHERE email = 'user@example.com';
```

---

### Increase User's Quota

Some power users might need more scans per day:

```sql
UPDATE public.profiles
SET scan_quota_per_day = 50
WHERE email = 'power-user@example.com';
```

Default is 10 scans/day. Adjust as needed.

---

## Monitoring Scans

### View All Scans

```sql
SELECT 
    s.id,
    s.created_at,
    p.email,
    s.repository_url,
    s.pr_number,
    s.status,
    s.findings_count,
    s.critical_count,
    s.high_count,
    s.duration_ms
FROM public.scans s
JOIN public.profiles p ON s.user_id = p.user_id
ORDER BY s.created_at DESC
LIMIT 50;
```

**Columns:**
- `status` - 'queued', 'running', 'completed', 'failed'
- `findings_count` - Total findings
- `critical_count` - Critical severity findings
- `duration_ms` - Scan time in milliseconds

---

### View Scans from Specific User

```sql
SELECT 
    s.id,
    s.created_at,
    s.repository_url,
    s.status,
    s.findings_count,
    s.critical_count
FROM public.scans s
JOIN public.profiles p ON s.user_id = p.user_id
WHERE p.email = 'user@example.com'
ORDER BY s.created_at DESC;
```

---

### View Findings from a Scan

```sql
SELECT 
    id,
    severity,
    category,
    title,
    file_path,
    line_start,
    line_end,
    description,
    status
FROM public.findings
WHERE scan_id = 'SCAN_ID_HERE'
ORDER BY severity DESC;
```

Replace `'SCAN_ID_HERE'` with the actual scan ID.

**Severity levels:**
- `critical` - Must fix (security issue)
- `high` - Should fix (major bug)
- `medium` - Consider fixing (code smell)
- `low` - Minor issue
- `info` - Information only

---

### View Critical Findings Across All Scans

```sql
SELECT 
    f.id,
    f.severity,
    f.title,
    f.file_path,
    s.repository_url,
    p.email,
    f.created_at
FROM public.findings f
JOIN public.scans s ON f.scan_id = s.id
JOIN public.profiles p ON s.user_id = p.user_id
WHERE f.severity = 'critical'
AND s.status = 'completed'
ORDER BY f.created_at DESC
LIMIT 100;
```

---

## Audit & Compliance

### View All Audit Logs

```sql
SELECT 
    user_id,
    action,
    resource_type,
    resource_id,
    details,
    ip_address,
    created_at
FROM public.audit_logs
ORDER BY created_at DESC
LIMIT 100;
```

**Logged actions:**
- `user.approved` - Admin approved a user
- `user.suspended` - Admin suspended a user
- `scan.created` - User created a scan
- `scan.completed` - Scan finished
- `finding.resolved` - User marked finding as resolved

---

### View Admin Actions Only

```sql
SELECT 
    u.email as admin_email,
    action,
    resource_type,
    details,
    created_at
FROM public.audit_logs al
JOIN auth.users u ON al.user_id = u.id
WHERE al.user_id IN (
    SELECT user_id FROM public.profiles WHERE role = 'admin'
)
ORDER BY al.created_at DESC;
```

---

### Export Audit Trail

```sql
SELECT 
    al.id,
    u.email,
    al.action,
    al.resource_type,
    al.resource_id,
    al.details,
    al.created_at
FROM public.audit_logs al
LEFT JOIN auth.users u ON al.user_id = u.id
ORDER BY al.created_at DESC;
```

Export results to CSV from Supabase dashboard.

---

## System Statistics

### Dashboard Overview

```sql
SELECT 
    (SELECT COUNT(*) FROM public.profiles WHERE status = 'approved') as active_users,
    (SELECT COUNT(*) FROM public.profiles WHERE status = 'pending') as pending_users,
    (SELECT COUNT(*) FROM public.profiles WHERE status = 'suspended') as suspended_users,
    (SELECT COUNT(*) FROM public.scans) as total_scans,
    (SELECT COUNT(*) FROM public.findings) as total_findings,
    (SELECT AVG(duration_ms) FROM public.scans WHERE status = 'completed') as avg_scan_time_ms;
```

---

### Usage by User

```sql
SELECT 
    p.email,
    COUNT(s.id) as total_scans,
    COALESCE(SUM(s.findings_count), 0) as total_findings,
    MAX(s.created_at) as last_scan_date,
    p.scan_quota_per_day,
    p.scans_used_today
FROM public.profiles p
LEFT JOIN public.scans s ON p.user_id = s.user_id
WHERE p.status = 'approved'
GROUP BY p.user_id, p.email, p.scan_quota_per_day, p.scans_used_today
ORDER BY total_scans DESC;
```

---

### Findings Severity Distribution

```sql
SELECT 
    severity,
    COUNT(*) as count,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) as percentage
FROM public.findings
GROUP BY severity
ORDER BY 
    CASE severity
        WHEN 'critical' THEN 1
        WHEN 'high' THEN 2
        WHEN 'medium' THEN 3
        WHEN 'low' THEN 4
        WHEN 'info' THEN 5
    END;
```

---

## Database Maintenance

### Reset All Quotas (Daily at Midnight)

The system automatically runs this via a trigger, but you can manually reset:

```sql
UPDATE public.profiles
SET 
    scans_used_today = 0,
    quota_reset_at = CURRENT_DATE
WHERE quota_reset_at < CURRENT_DATE;
```

---

### Archive Old Scans (Optional)

Keep scans for 90 days, then archive:

```sql
-- View scans older than 90 days
SELECT COUNT(*) as old_scans
FROM public.scans
WHERE created_at < NOW() - INTERVAL '90 days';

-- You can export them before deleting
-- Then delete (WARNING: this is permanent!)
-- DELETE FROM public.scans 
-- WHERE created_at < NOW() - INTERVAL '90 days';
```

---

### Database Size & Usage

```sql
-- Check database size
SELECT 
    schemaname,
    tablename,
    pg_size_pretty(pg_total_relation_size(schemaname||'.'||tablename)) as size
FROM pg_tables
WHERE schemaname = 'public'
ORDER BY pg_total_relation_size(schemaname||'.'||tablename) DESC;
```

---

## Troubleshooting

### User Stuck on "Pending Approval"

1. Check if they're in the database:
```sql
SELECT * FROM public.profiles WHERE email = 'user@example.com';
```

2. If they exist, approve them:
```sql
UPDATE public.profiles
SET status = 'approved'
WHERE email = 'user@example.com';
```

3. Have them clear cookies and refresh browser

---

### Scan Not Running

Check scan status:
```sql
SELECT 
    id,
    status,
    error,
    created_at,
    started_at,
    completed_at
FROM public.scans
WHERE id = 'SCAN_ID'
LIMIT 1;
```

If `error` field has a message, that's the issue.

---

### User Can't See Their Scans

Check RLS policies are enabled:

```sql
-- Verify RLS is on
SELECT schemaname, tablename, rowsecurity
FROM pg_tables
WHERE schemaname = 'public'
AND tablename IN ('profiles', 'scans', 'findings');
```

Should show `rowsecurity = true` for all tables.

---

## Security Best Practices

✅ **DO:**
- Regularly review audit logs
- Approve only trusted users
- Monitor critical findings
- Rotate admin access if needed
- Keep API keys secure

❌ **DON'T:**
- Share admin credentials
- Expose API keys in code
- Delete scans without backup
- Approve users without verification
- Grant admin role to untrusted users

---

## Contact & Support

For issues not covered here:
1. Check `DEPLOYMENT_GUIDE.md` for setup issues
2. Check `VERIFY_SETUP.md` for verification steps
3. Review Supabase documentation
4. Check application logs in browser console (F12)

---

## Quick Commands Reference

```bash
# View all users
SELECT COUNT(*) FROM public.profiles;

# View pending approvals
SELECT COUNT(*) FROM public.profiles WHERE status = 'pending';

# View your stats
SELECT * FROM public.profiles WHERE email = 'ravihbhatt05@gmail.com';

# View total scans
SELECT COUNT(*) FROM public.scans;

# View total findings
SELECT COUNT(*) FROM public.findings;

# System health check
SELECT 'Connected!' as status, NOW() as timestamp;
```

---

**You're all set! Your admin panel is ready to manage CodeSentinel AI. 🎉**
