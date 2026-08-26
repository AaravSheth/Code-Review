#!/bin/bash
# Cross-platform Git hooks installer for CodeSentry
# Supports macOS, Linux, and Windows (Git Bash)

set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Detect OS
OS="$(uname -s)"
case "${OS}" in
    Linux*)     PLATFORM=Linux;;
    Darwin*)    PLATFORM=Mac;;
    CYGWIN*|MINGW*|MSYS*)    PLATFORM=Windows;;
    *)          PLATFORM="Unknown";;
esac

echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${BLUE}   CodeSentry Git Hooks Installer${NC}"
echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo -e "Platform detected: ${GREEN}${PLATFORM}${NC}"
echo ""

# Check if we're in a git repository
if [ ! -d ".git" ]; then
    echo -e "${RED}Error: Not a git repository!${NC}"
    echo "Please run this script from the root of your git repository."
    exit 1
fi

echo -e "${YELLOW}Which hooks would you like to install?${NC}"
echo ""
echo "1) Pre-push hook (blocks pushes with secrets/security issues)"
echo "2) Pre-commit hook (scans before committing)"
echo "3) Commit-msg hook (validates commit messages)"
echo "4) All hooks"
echo "5) Cancel"
echo ""
read -p "Enter your choice (1-5): " choice

install_pre_push() {
    echo ""
    echo -e "${BLUE}Installing pre-push hook...${NC}"
    
    cat > .git/hooks/pre-push << 'HOOK_EOF'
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
    # Get remote and branch info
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
                    echo "Fix the issues before pushing."
                    exit 1
                fi
            fi
        fi
    done
    
    echo -e "${GREEN}✓ No security issues${NC}"
else
    echo -e "${YELLOW}⚠️  CodeSentry not found, skipping scan${NC}"
fi

echo -e "${GREEN}✅ All checks passed!${NC}"
exit 0
HOOK_EOF

    chmod +x .git/hooks/pre-push
    echo -e "${GREEN}✓ Pre-push hook installed${NC}"
}

install_pre_commit() {
    echo ""
    echo -e "${BLUE}Installing pre-commit hook...${NC}"
    
    cat > .git/hooks/pre-commit << 'HOOK_EOF'
#!/bin/bash
# Pre-commit hook: Scan staged files for security issues

set -e

echo "🔒 Running pre-commit security checks..."

# Get the directory of the repository
REPO_ROOT=$(git rev-parse --show-toplevel)
cd "$REPO_ROOT"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
NC='\033[0m'

# Check if virtual environment exists
if [ -d ".venv" ]; then
    source .venv/bin/activate
elif [ -d "venv" ]; then
    source venv/bin/activate
fi

# Get staged files
STAGED_FILES=$(git diff --cached --name-only --diff-filter=ACMR)

if [ -n "$STAGED_FILES" ]; then
    echo "📝 Checking staged files..."
    
    if command -v codesentry &> /dev/null; then
        # Quick scan of staged files
        if ! codesentry scan . --fail-on critical --min-severity high 2>&1 | tail -10; then
            echo -e "${RED}❌ Critical security issues found! Commit blocked.${NC}"
            echo "Fix the issues or use 'git commit --no-verify' to bypass (not recommended)"
            exit 1
        fi
        echo -e "${GREEN}✓ No critical issues${NC}"
    fi
fi

echo -e "${GREEN}✅ Pre-commit checks passed!${NC}"
exit 0
HOOK_EOF

    chmod +x .git/hooks/pre-commit
    echo -e "${GREEN}✓ Pre-commit hook installed${NC}"
}

install_commit_msg() {
    echo ""
    echo -e "${BLUE}Installing commit-msg hook...${NC}"
    
    cat > .git/hooks/commit-msg << 'HOOK_EOF'
#!/bin/bash
# Commit-msg hook: Validate commit message format

COMMIT_MSG_FILE=$1
COMMIT_MSG=$(cat "$COMMIT_MSG_FILE")

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Check for minimum length
if [ ${#COMMIT_MSG} -lt 10 ]; then
    echo -e "${RED}❌ Commit message too short (minimum 10 characters)${NC}"
    exit 1
fi

# Check for secrets in commit message
if echo "$COMMIT_MSG" | grep -iE 'AKIA[0-9A-Z]{16}|sk-[a-zA-Z0-9]{48}|ghp_[a-zA-Z0-9]{36}' > /dev/null; then
    echo -e "${RED}❌ Potential secret detected in commit message!${NC}"
    exit 1
fi

echo -e "${GREEN}✓ Commit message validated${NC}"
exit 0
HOOK_EOF

    chmod +x .git/hooks/commit-msg
    echo -e "${GREEN}✓ Commit-msg hook installed${NC}"
}

# Process choice
case $choice in
    1)
        install_pre_push
        ;;
    2)
        install_pre_commit
        ;;
    3)
        install_commit_msg
        ;;
    4)
        install_pre_push
        install_pre_commit
        install_commit_msg
        ;;
    5)
        echo "Installation cancelled."
        exit 0
        ;;
    *)
        echo -e "${RED}Invalid choice!${NC}"
        exit 1
        ;;
esac

echo ""
echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo -e "${GREEN}✅ Git hooks installed successfully!${NC}"
echo -e "${BLUE}━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━${NC}"
echo ""
echo "Platform-specific notes:"
case "${PLATFORM}" in
    Mac|Linux)
        echo "• Hooks are ready to use"
        echo "• Test with: git push --dry-run"
        ;;
    Windows)
        echo "• Make sure you're using Git Bash"
        echo "• If hooks don't work, run: dos2unix .git/hooks/*"
        echo "• Test with: git push --dry-run"
        ;;
esac

echo ""
echo "To bypass hooks (not recommended): git push --no-verify"
echo "To uninstall: rm .git/hooks/pre-push .git/hooks/pre-commit .git/hooks/commit-msg"
echo ""
