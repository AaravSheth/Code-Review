# CLI Authentication Guide

## Security: Only Approved Users Can Use CLI

When you run `codesentry scan`, the CLI now requires authentication:

### First Time Setup

```bash
codesentry scan --url https://github.com/owner/repo
```

You'll see:
```
🔐 CodeSentinel AI - CLI Authentication
==================================================
Email: your-email@gmail.com
API Key: (paste from Supabase)
✅ Access granted
✅ Credentials cached
```

### Get Your API Key

1. Go to [supabase.com](https://supabase.com) → Your Project
2. Click **Settings** → **API**
3. Copy the **"anon public"** key
4. Paste it when prompted

### What Gets Checked

- ✅ User exists in database
- ✅ User status is "approved"
- ✅ Daily scan quota remaining
- ✅ No suspicious access patterns

### Access Denied?

**"User not approved"**
→ Admin must approve you first (SQL query in ADMIN_GUIDE.md)

**"Daily quota exceeded"**
→ Contact admin to increase your quota or wait until tomorrow

**"Account suspended"**
→ Admin suspended your access

### Cached Credentials

Your credentials are cached locally in: `~/.codesentry/auth.json`

To clear cache:
```bash
codesentry auth clear
```

### Important Security Notes

- API key is stored locally only, never sent to server
- Each scan logs your email in audit trail
- Admin can see all your scans
- Never share your API key

### Multiple Users on Same Machine

Each user must authenticate separately:
```bash
codesentry auth clear
codesentry scan --url ...
# Enter your email & API key
```

---

## For Admins

### View CLI Access Logs

```sql
SELECT 
    user_id,
    action,
    details,
    created_at
FROM audit_logs
WHERE action LIKE 'cli.%'
ORDER BY created_at DESC;
```

### Revoke User's CLI Access

```sql
UPDATE profiles
SET status = 'suspended'
WHERE email = 'user@example.com';
```

User will immediately get "Account suspended" error.

---

## Environment Variables

For automated/headless use, set:

```bash
export CODESENTRY_EMAIL=your-email@gmail.com
export CODESENTRY_API_KEY=your-supabase-anon-key
```

Then CLI won't prompt for auth:
```bash
codesentry scan --url https://github.com/owner/repo
```

⚠️ **WARNING**: Only use in secure environments!

---

## Troubleshooting

### "API Key invalid"
- Make sure you copied the **anon public** key, not the service role key
- Check for extra spaces when pasting

### "Connection failed"
- Check your internet connection
- Verify Supabase project is running
- Check `NEXT_PUBLIC_SUPABASE_URL` is set

### "Email not found"
- Make sure you signed up first at the web dashboard
- Check your email is exactly correct (case-sensitive)
- Ask admin to create your account manually

---

## Flow Diagram

```
User runs: codesentry scan --url <repo>
    ↓
Check ~/.codesentry/auth.json for cached credentials
    ↓
Found cache? → Verify still valid (call Supabase)
    ↓ No cache
Prompt for email & API key
    ↓
Verify with Supabase:
  - User exists?
  - Status = approved?
  - Quota remaining?
    ↓ All checks pass
Cache credentials locally
    ↓
Execute scan
    ↓
Log action to audit_logs table
```

---

## Next Steps

1. ✅ Install CodeSentinel: `pip install -e .`
2. ✅ Run CLI: `codesentry scan --url ...`
3. ✅ Authenticate with your email
4. ✅ Paste your Supabase API key
5. ✅ Scan runs with your credentials
6. ✅ Results uploaded to Supabase

Easy, secure, and fully logged! 🎉
