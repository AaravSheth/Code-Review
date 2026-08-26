# Pre-Push Security Protection

## Overview

This repository is protected by an automated pre-push Git hook that prevents accidental exposure of sensitive data and security vulnerabilities.

## What It Does

The pre-push hook automatically runs before every `git push` and:

1. ✅ **Runs all Python tests** - Ensures code quality
2. 🔍 **Scans for secrets** - Detects API keys, tokens, passwords, and credentials
3. 🛡️ **Blocks the push** - Prevents pushing if any critical issues are found
4. 📋 **Provides detailed reports** - Shows exactly what was found and how to fix it

## What Gets Detected

### Critical Secrets
- AWS Access Keys (AKIA..., ASIA...)
- OpenAI API Keys (sk-...)
- GitHub Tokens (ghp_..., gho_..., ghu_...)
- Stripe API Keys (sk_live_..., sk_test_...)
- Google API Keys (AIza...)
- Database connection strings with passwords
- Private SSH/RSA keys
- GitLab tokens
- Groq API keys
- And many more...

### Security Issues
- SQL injection vulnerabilities
- Command injection risks
- Hardcoded credentials
- Insecure patterns (shell=True, verify=False)
- PII exposure

## How It Works

When you try to push:

```bash
git push origin main
```

The hook will:
1. Activate the Python virtual environment
2. Run pytest to verify all tests pass
3. Run CodeSentry to scan changed files for secrets
4. Run pattern matching for common secret formats
5. Check frontend tests if web files changed

If **any** critical issues are found, the push is **blocked** with a detailed report.

## Example Output (Blocked Push)

```
🔒 Running pre-push security checks...
🧪 Running Python tests...
✓ Python tests passed
🔍 Scanning for secrets and sensitive data...
❌ SECURITY ISSUES DETECTED! Push blocked.

╭─ !! AWS access key ID committed to the repository  [critical/high] ───╮
│ test-file.py:5                                                         │
│   AWS_ACCESS_KEY="AKIAIOSFODNN7EXAMPLE"                               │
│                                                                        │
│ Fix: Deactivate the key in IAM now, then load it from the environment.│
╰────────────────────────────────────────────────────────────────────────╯

error: failed to push some refs
```

## What To Do If Your Push Is Blocked

1. **Review the output** - The hook tells you exactly which files and lines contain issues
2. **Remove or fix the secrets**:
   - Move credentials to environment variables
   - Use `.env` files (already gitignored)
   - Use secret management services
   - Replace test fixtures with obvious placeholders
3. **Commit the fixes**
4. **Try pushing again**

### For Test Files

If you need fake credentials in test files, use **obvious placeholders**:

```python
# ❌ Bad - triggers detection
AWS_KEY = "AKIAIOSFODNN7EXAMPLE"

# ✅ Good - obvious placeholder
AWS_KEY = "AKIA1234567890ABCDEF"  # Fake test key
AWS_KEY = "test-fake-aws-key-not-real"
```

## Bypassing the Hook (Not Recommended)

If you absolutely must bypass the hook (emergency only):

```bash
git push --no-verify
```

⚠️ **Warning:** This defeats the security protection. Only use in emergencies and understand the risks.

## Technical Details

### Hook Location
- File: `.git/hooks/pre-push`
- Language: Bash
- Executable: Yes (chmod +x)

### Dependencies
- Python virtual environment (`.venv`)
- CodeSentry CLI (`codesentry`)
- pytest
- Git

### What Gets Scanned
- Only files in the commits being pushed (not the entire repo)
- Compares against remote branch to find new/changed files
- Uses git diff to check for suspicious patterns

## Testing the Hook

To verify the hook is working:

```bash
# Create a test file with fake secrets
echo 'KEY = "AKIAIOSFODNN7EXAMPLE"' > test.py

# Try to commit and push
git add test.py
git commit -m "Test"
git push origin main

# Should see: ❌ SECURITY ISSUES DETECTED! Push blocked.

# Clean up
git reset --soft HEAD~1
rm test.py
```

## Continuous Integration

The same security checks also run in CI/CD:
- GitHub Actions workflow: `.github/workflows/ci.yml`
- Runs on every push and pull request
- Provides redundant protection layer

## Maintaining the Hook

The hook is a local file and needs to be:
- Re-applied if you delete `.git` directory
- Shared with team members (they need to copy it)
- Updated when security rules change

To reinstall:
```bash
chmod +x .git/hooks/pre-push
```

## Support

If you have questions or the hook is causing issues:
1. Check this document first
2. Review the hook code: `.git/hooks/pre-push`
3. Check test output for specific failures
4. Contact the security team for guidance

## Version History

- **v1.0** (2026-08-26) - Initial pre-push hook with secret detection
  - Python test execution
  - CodeSentry integration
  - Pattern-based secret detection
  - Frontend test support
