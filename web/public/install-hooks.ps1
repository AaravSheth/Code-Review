# Cross-platform Git hooks installer for CodeSentry (PowerShell version)
# For Windows users who prefer PowerShell over Git Bash

param(
    [Parameter()]
    [ValidateSet('pre-push', 'pre-commit', 'commit-msg', 'all')]
    [string]$Hook = ''
)

$ErrorActionPreference = "Stop"

# Colors for PowerShell
function Write-ColoredText {
    param(
        [string]$Text,
        [ConsoleColor]$Color = [ConsoleColor]::White
    )
    $oldColor = $Host.UI.RawUI.ForegroundColor
    $Host.UI.RawUI.ForegroundColor = $Color
    Write-Host $Text
    $Host.UI.RawUI.ForegroundColor = $oldColor
}

Write-ColoredText "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -Color Cyan
Write-ColoredText "   CodeSentry Git Hooks Installer (PowerShell)" -Color Cyan
Write-ColoredText "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -Color Cyan
Write-Host ""
Write-ColoredText "Platform: Windows (PowerShell)" -Color Green
Write-Host ""

# Check if we're in a git repository
if (-not (Test-Path ".git")) {
    Write-ColoredText "Error: Not a git repository!" -Color Red
    Write-Host "Please run this script from the root of your git repository."
    exit 1
}

# Interactive menu if no hook specified
if ([string]::IsNullOrEmpty($Hook)) {
    Write-ColoredText "Which hooks would you like to install?" -Color Yellow
    Write-Host ""
    Write-Host "1) Pre-push hook (blocks pushes with secrets/security issues)"
    Write-Host "2) Pre-commit hook (scans before committing)"
    Write-Host "3) Commit-msg hook (validates commit messages)"
    Write-Host "4) All hooks"
    Write-Host "5) Cancel"
    Write-Host ""
    
    $choice = Read-Host "Enter your choice (1-5)"
    
    switch ($choice) {
        "1" { $Hook = "pre-push" }
        "2" { $Hook = "pre-commit" }
        "3" { $Hook = "commit-msg" }
        "4" { $Hook = "all" }
        "5" { 
            Write-Host "Installation cancelled."
            exit 0
        }
        default {
            Write-ColoredText "Invalid choice!" -Color Red
            exit 1
        }
    }
}

function Install-PrePushHook {
    Write-Host ""
    Write-ColoredText "Installing pre-push hook..." -Color Cyan
    
    $hookContent = @'
#!/bin/bash
# Pre-push hook: Run security scans to prevent pushing sensitive data

set -e

echo "🔒 Running pre-push security checks..."

# Get the directory of the repository
REPO_ROOT=$(git rev-parse --show-toplevel)
cd "$REPO_ROOT"

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Check if virtual environment exists
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

# Run Python tests
echo "🧪 Running tests..."
if ! python -m pytest tests/ -q --tb=short 2>&1 | grep -E "passed|failed|error" | head -5; then
    echo -e "${RED}❌ Tests failed! Push blocked.${NC}"
    exit 1
fi
echo -e "${GREEN}✓ Tests passed${NC}"

# Run CodeSentry scan
echo "🔍 Scanning for secrets..."
if command -v codesentry &> /dev/null; then
    remote="$1"
    url="$2"
    
    while read local_ref local_sha remote_ref remote_sha
    do
        if [ "$local_sha" != "0000000000000000000000000000000000000000" ]; then
            if [ "$remote_sha" = "0000000000000000000000000000000000000000" ]; then
                range="$local_sha"
            else
                range="$remote_sha..$local_sha"
            fi
            
            files=$(git diff --name-only --diff-filter=ACMR "$range" 2>/dev/null || echo "")
            
            if [ -n "$files" ]; then
                if ! codesentry scan . --fail-on high 2>&1 | tail -20; then
                    echo -e "${RED}❌ Security issues detected! Push blocked.${NC}"
                    exit 1
                fi
            fi
        fi
    done
    
    echo -e "${GREEN}✓ No security issues${NC}"
else
    echo -e "${YELLOW}⚠️  CodeSentry not found${NC}"
fi

echo -e "${GREEN}✅ All checks passed!${NC}"
exit 0
'@

    $hookContent | Out-File -FilePath ".git\hooks\pre-push" -Encoding UTF8 -NoNewline
    Write-ColoredText "✓ Pre-push hook installed" -Color Green
}

function Install-PreCommitHook {
    Write-Host ""
    Write-ColoredText "Installing pre-commit hook..." -Color Cyan
    
    $hookContent = @'
#!/bin/bash
# Pre-commit hook: Scan staged files for security issues

set -e

echo "🔒 Running pre-commit security checks..."

REPO_ROOT=$(git rev-parse --show-toplevel)
cd "$REPO_ROOT"

RED='\033[0;31m'
GREEN='\033[0;32m'
NC='\033[0m'

if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

STAGED_FILES=$(git diff --cached --name-only --diff-filter=ACMR)

if [ -n "$STAGED_FILES" ]; then
    echo "📝 Checking staged files..."
    
    if command -v codesentry &> /dev/null; then
        if ! codesentry scan . --fail-on critical --min-severity high 2>&1 | tail -10; then
            echo -e "${RED}❌ Critical issues found! Commit blocked.${NC}"
            exit 1
        fi
        echo -e "${GREEN}✓ No critical issues${NC}"
    fi
fi

echo -e "${GREEN}✅ Pre-commit checks passed!${NC}"
exit 0
'@

    $hookContent | Out-File -FilePath ".git\hooks\pre-commit" -Encoding UTF8 -NoNewline
    Write-ColoredText "✓ Pre-commit hook installed" -Color Green
}

function Install-CommitMsgHook {
    Write-Host ""
    Write-ColoredText "Installing commit-msg hook..." -Color Cyan
    
    $hookContent = @'
#!/bin/bash
# Commit-msg hook: Validate commit message format

COMMIT_MSG_FILE=$1
COMMIT_MSG=$(cat "$COMMIT_MSG_FILE")

RED='\033[0;31m'
GREEN='\033[0;32m'
NC='\033[0m'

if [ ${#COMMIT_MSG} -lt 10 ]; then
    echo -e "${RED}❌ Commit message too short (minimum 10 characters)${NC}"
    exit 1
fi

if echo "$COMMIT_MSG" | grep -iE 'AKIA[0-9A-Z]{16}|sk-[a-zA-Z0-9]{48}|ghp_[a-zA-Z0-9]{36}' > /dev/null; then
    echo -e "${RED}❌ Potential secret detected in commit message!${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Commit message validated${NC}"
exit 0
'@

    $hookContent | Out-File -FilePath ".git\hooks\commit-msg" -Encoding UTF8 -NoNewline
    Write-ColoredText "✓ Commit-msg hook installed" -Color Green
}

# Install based on selection
switch ($Hook.ToLower()) {
    "pre-push" { Install-PrePushHook }
    "pre-commit" { Install-PreCommitHook }
    "commit-msg" { Install-CommitMsgHook }
    "all" {
        Install-PrePushHook
        Install-PreCommitHook
        Install-CommitMsgHook
    }
}

Write-Host ""
Write-ColoredText "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -Color Cyan
Write-ColoredText "✅ Git hooks installed successfully!" -Color Green
Write-ColoredText "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━" -Color Cyan
Write-Host ""
Write-ColoredText "Windows Setup Notes:" -Color Yellow
Write-Host "• Hooks require Git Bash to run"
Write-Host "• Ensure Git for Windows is installed"
Write-Host "• Test with: git push --dry-run"
Write-Host ""
Write-ColoredText "To bypass hooks: git push --no-verify" -Color Yellow
Write-ColoredText "To uninstall: Remove-Item .git\hooks\pre-push,.git\hooks\pre-commit,.git\hooks\commit-msg" -Color Yellow
Write-Host ""
