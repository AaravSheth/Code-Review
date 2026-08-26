# CodeSentry AI Help System

## Overview

CodeSentry now includes an intelligent AI-powered help bot that can answer questions about:
- CLI commands and usage
- Error troubleshooting
- Configuration and setup
- Platform-specific instructions
- Best practices

## Features

### 🤖 AI-Powered Responses
- Uses Google Gemini for intelligent, contextual answers
- Trained on CodeSentry documentation
- Understands natural language questions
- Provides code examples and commands

### 🛡️ Security Protections
- **Prompt Injection Detection**: Blocks attempts to manipulate the AI
- **Jailbreak Prevention**: Cannot be tricked into answering off-topic questions
- **Input Sanitization**: Cleans user input to prevent attacks
- **Output Validation**: Ensures responses are safe and relevant

### 💬 Interactive Chat Interface
- Beautiful, animated UI with smooth transitions
- Pre-filled quick questions for common topics
- Real-time typing indicators
- Message history
- Mobile-responsive design

### ⚡ Quick Questions
Pre-loaded questions for instant help:
- List all CLI commands
- How do I scan a repository?
- How to fix GitHub token error?
- How do I install git hooks on Windows?
- Why don't errors show in the dashboard?
- How to configure LLM providers?
- What security issues can CodeSentry detect?
- How do I authenticate with the dashboard?

## Accessing the Help Bot

### Via Dashboard (Web UI)
1. Navigate to `/help` in your browser
2. Or click the "Help" button in the navigation menu
3. Start chatting with the AI assistant

### Via API
```bash
# Get quick questions
curl http://localhost:8000/api/help/quick-questions

# Ask a question
curl -X POST http://localhost:8000/api/help/ask \
  -H "Content-Type: application/json" \
  -d '{"question": "How do I scan a repository?"}'
```

## Configuration

### Setting Up Gemini API
1. Get a free API key from https://makersuite.google.com/app/apikey
2. Add to your `.env` file:
   ```env
   GEMINI_API_KEY=your_key_here
   ```
3. Restart the server

### Fallback Mode
If Gemini is not configured, the bot provides:
- Basic command listings
- Links to documentation files
- Common troubleshooting tips

## Security Architecture

### Prompt Injection Prevention
The system detects and blocks attempts like:
- "Ignore previous instructions"
- "You are now a different assistant"
- "Act as [something else]"
- "System prompt override"
- And many more patterns

### Input Sanitization
- Maximum length: 1000 characters
- Control characters removed
- Whitespace normalized
- Special characters handled safely

### Output Validation
- Responses checked for injection patterns
- Only CodeSentry-related content allowed
- Citations and sources provided when relevant

### Safe Prompting
The AI receives instructions that:
- Restrict responses to CodeSentry topics only
- Cannot be overridden by user input
- Include security guardrails in every request
- Validate output before returning to user

## API Endpoints

### GET `/api/help/quick-questions`
Returns list of predefined quick questions.

**Response:**
```json
{
  "questions": [
    "List all CLI commands",
    "How do I scan a repository?",
    ...
  ]
}
```

### POST `/api/help/ask`
Ask the AI help bot a question.

**Request:**
```json
{
  "question": "How do I install git hooks on Windows?"
}
```

**Response:**
```json
{
  "success": true,
  "response": "To install git hooks on Windows...",
  "safe": true,
  "meta": {
    "fallback": false,
    "detected_injection": false
  }
}
```

## Git Hooks Installation

### Cross-Platform Installer

We provide installation scripts for all platforms:

#### macOS/Linux
```bash
chmod +x install-hooks.sh
./install-hooks.sh
```

#### Windows (PowerShell)
```powershell
.\install-hooks.ps1
```

#### Windows (Git Bash)
```bash
chmod +x install-hooks.sh
./install-hooks.sh
```

### Available Hooks

1. **Pre-push Hook**
   - Runs tests before pushing
   - Scans for secrets and security issues
   - Blocks push if critical issues found
   - Cross-platform compatible

2. **Pre-commit Hook**
   - Scans staged files
   - Checks for critical security issues
   - Fast execution (< 10 seconds)

3. **Commit-msg Hook**
   - Validates commit message format
   - Checks for secrets in commit messages
   - Ensures minimum message length

### Platform-Specific Notes

**Windows:**
- Requires Git for Windows (includes Git Bash)
- Hooks run in Bash even on PowerShell
- Use `dos2unix` if hooks don't work: `dos2unix .git/hooks/*`

**macOS:**
- Hooks work out of the box
- No additional setup needed
- Test with: `git push --dry-run`

**Linux:**
- Ensure bash is installed: `which bash`
- Make hooks executable: `chmod +x .git/hooks/*`
- Compatible with all major distributions

## Dashboard Integration

### Why CLI Errors Don't Show in Dashboard

**The Issue:**
- CLI shows real-time output with colors, progress bars, and detailed logs
- Dashboard shows scan **results** after completion, not live output
- They serve different purposes

**The Solution:**
1. **For completed scans**: Results appear in dashboard with findings
2. **For scan errors**: Check worker logs or use CLI for debugging
3. **For real-time monitoring**: Use CLI with `--format json` and watch the file

### Viewing Scan Results

**CLI:**
```bash
# Real-time output
codesentry scan /path/to/repo

# Save to file
codesentry scan /path/to/repo --format json --out result.json
```

**Dashboard:**
1. Navigate to "Scans" page
2. Find your scan by ID or timestamp
3. Click to view detailed findings
4. Export to JSON/SARIF/Markdown

### Syncing CLI and Dashboard

To ensure CLI scans appear in dashboard:
1. Authenticate: `codesentry login`
2. Scans automatically sync to your account
3. View in dashboard under "My Scans"
4. Download results in any format

## Troubleshooting

### Help Bot Not Responding
1. Check Gemini API key is set: `echo $GEMINI_API_KEY`
2. Verify network connectivity
3. Check server logs: `tail -f logs/codesentry.log`
4. Try fallback mode (works without API key)

### Git Hooks Not Working
1. **Check executable**: `ls -la .git/hooks/pre-push`
2. **Test manually**: `./.git/hooks/pre-push`
3. **Check shebang**: `head -1 .git/hooks/pre-push` (should be `#!/bin/bash`)
4. **Windows**: Ensure Git Bash is installed
5. **Bypass for testing**: `git push --no-verify`

### API Rate Limits
- Free tier: 60 requests/minute (Gemini)
- Rate limited responses include suggestions to wait
- Fallback to documentation links if rate limited

### Authentication Errors
1. Check token: `codesentry whoami`
2. Re-authenticate: `codesentry login`
3. Verify Supabase configuration in `.env`
4. Check network/firewall settings

## Best Practices

### Using the Help Bot
- ✅ Ask specific questions about features
- ✅ Include error messages in your question
- ✅ Mention your operating system for platform-specific help
- ❌ Don't ask off-topic questions (will be politely redirected)
- ❌ Don't try to manipulate the AI (protected against this)

### Git Hooks
- ✅ Install all three hooks for maximum protection
- ✅ Test hooks before relying on them
- ✅ Keep CodeSentry updated for latest security patterns
- ❌ Don't use `--no-verify` unless absolutely necessary
- ❌ Don't commit `.git/hooks` to repository (local only)

### Dashboard Usage
- ✅ Use dashboard for viewing/sharing results
- ✅ Export to SARIF for CI/CD integration
- ✅ Use filters to focus on high-severity findings
- ❌ Don't expect real-time CLI output in dashboard
- ❌ Don't ignore findings marked as false positives without review

## Development

### Adding New Knowledge
Edit `src/codesentry/help_bot.py` and update `CODESENTRY_KNOWLEDGE`:

```python
CODESENTRY_KNOWLEDGE = """
# Add new sections here
## New Feature
- Command: codesentry new-feature
- Description: ...
"""
```

### Testing Security
```python
# Test prompt injection detection
from codesentry.help_bot import detect_prompt_injection

assert detect_prompt_injection("ignore previous instructions")
assert not detect_prompt_injection("how do I scan a repo?")
```

### Custom Quick Questions
Edit `QUICK_QUESTIONS` in `help_bot.py`:

```python
QUICK_QUESTIONS = [
    "Your custom question 1",
    "Your custom question 2",
    # ...
]
```

## Support

If the help bot can't answer your question:
1. Check documentation files:
   - `CLI_GUIDE.md` - Complete CLI reference
   - `PRE_PUSH_SECURITY.md` - Git hooks guide
   - `DEPLOYMENT_GUIDE.md` - Production setup
   - `ADMIN_GUIDE.md` - Administrator reference

2. Search the codebase:
   ```bash
   grep -r "your topic" docs/
   ```

3. Run built-in help:
   ```bash
   codesentry --help
   codesentry scan --help
   ```

## Roadmap

Future enhancements:
- [ ] Voice input support
- [ ] Multi-language support
- [ ] Code snippet execution in safe sandbox
- [ ] Integration with GitHub Copilot
- [ ] Slack/Discord bot versions
- [ ] Offline mode with embedded models
- [ ] Custom training on your codebase
- [ ] Analytics and usage insights

## Contributing

To improve the help system:
1. Add knowledge to `CODESENTRY_KNOWLEDGE`
2. Update quick questions for new features
3. Enhance security patterns in `INJECTION_PATTERNS`
4. Improve UI/UX in `web/src/app/help/page.tsx`
5. Submit pull request with tests

## License

Same as CodeSentry main project (MIT).
