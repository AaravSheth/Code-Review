#!/bin/bash

# Test Local Setup Script
# Run this to verify everything works before deploying

set -e

echo "🧪 Testing CodeSentinel AI Local Setup"
echo "======================================"
echo ""

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

# Check .env files
echo "📝 Checking configuration files..."

if [ ! -f .env ]; then
    echo -e "${RED}❌ .env file not found!${NC}"
    echo "   Run: cp .env.example .env"
    echo "   Then edit .env with your credentials"
    exit 1
fi

if [ ! -f web/.env.local ]; then
    echo -e "${RED}❌ web/.env.local file not found!${NC}"
    echo "   Run: cp web/.env.local.example web/.env.local"
    echo "   Then edit web/.env.local with your credentials"
    exit 1
fi

echo -e "${GREEN}✅ Configuration files found${NC}"

# Check required env vars
echo ""
echo "🔑 Checking environment variables..."

source .env

if [ -z "$NEXT_PUBLIC_SUPABASE_URL" ]; then
    echo -e "${RED}❌ NEXT_PUBLIC_SUPABASE_URL not set in .env${NC}"
    exit 1
fi

if [ -z "$NEXT_PUBLIC_SUPABASE_ANON_KEY" ]; then
    echo -e "${RED}❌ NEXT_PUBLIC_SUPABASE_ANON_KEY not set in .env${NC}"
    exit 1
fi

if [ -z "$GOOGLE_API_KEY" ] && [ -z "$OPENAI_API_KEY" ]; then
    echo -e "${YELLOW}⚠️  No AI API key found (GOOGLE_API_KEY or OPENAI_API_KEY)${NC}"
    echo "   AI analysis will be disabled"
fi

echo -e "${GREEN}✅ Required environment variables set${NC}"

# Check Python installation
echo ""
echo "🐍 Checking Python setup..."

if ! command -v python3 &> /dev/null; then
    echo -e "${RED}❌ Python 3 not found${NC}"
    exit 1
fi

if ! python3 -c "import codesentry" 2>/dev/null; then
    echo -e "${YELLOW}⚠️  codesentry package not installed${NC}"
    echo "   Run: pip install -e ."
else
    echo -e "${GREEN}✅ Python package installed${NC}"
fi

# Check Node.js installation
echo ""
echo "📦 Checking Node.js setup..."

if ! command -v node &> /dev/null; then
    echo -e "${RED}❌ Node.js not found${NC}"
    exit 1
fi

if [ ! -d "web/node_modules" ]; then
    echo -e "${YELLOW}⚠️  web/node_modules not found${NC}"
    echo "   Run: cd web && npm install"
else
    echo -e "${GREEN}✅ Node modules installed${NC}"
fi

# Test CLI
echo ""
echo "🔧 Testing CLI..."

if command -v codesentry &> /dev/null; then
    echo -e "${GREEN}✅ CLI command available${NC}"
    codesentry --version || true
else
    echo -e "${YELLOW}⚠️  CLI command not found${NC}"
    echo "   Run: pip install -e ."
fi

# Summary
echo ""
echo "📊 Summary"
echo "=========="
echo ""

echo "Ready to start:"
echo "  1. cd web"
echo "  2. npm run dev"
echo "  3. Open http://localhost:3000"
echo ""

if [ -z "$GOOGLE_API_KEY" ] && [ -z "$OPENAI_API_KEY" ]; then
    echo -e "${YELLOW}⚠️  Remember to add AI API key for full functionality${NC}"
fi

echo ""
echo -e "${GREEN}✅ Basic setup looks good!${NC}"
echo ""
echo "Next steps:"
echo "  - Make sure Supabase schema is loaded"
echo "  - Enable Google Auth in Supabase"
echo "  - Start dev server and test login"
echo ""
