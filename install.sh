#!/bin/bash

# CodeSentinel AI - Quick Install Script
# This script sets up the complete environment in one go

set -e  # Exit on error

echo "🚀 CodeSentinel AI - Quick Installer"
echo "===================================="
echo ""

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check prerequisites
echo "📋 Checking prerequisites..."

command -v python3 >/dev/null 2>&1 || { echo -e "${RED}❌ Python 3 is required but not installed.${NC}" >&2; exit 1; }
command -v node >/dev/null 2>&1 || { echo -e "${RED}❌ Node.js is required but not installed.${NC}" >&2; exit 1; }
command -v npm >/dev/null 2>&1 || { echo -e "${RED}❌ npm is required but not installed.${NC}" >&2; exit 1; }

PYTHON_VERSION=$(python3 --version | cut -d ' ' -f 2 | cut -d '.' -f 1-2)
NODE_VERSION=$(node --version | cut -d 'v' -f 2 | cut -d '.' -f 1)

echo -e "${GREEN}✅ Python $PYTHON_VERSION detected${NC}"
echo -e "${GREEN}✅ Node.js $NODE_VERSION detected${NC}"
echo ""

# Install Python dependencies
echo "📦 Installing Python dependencies..."
python3 -m pip install --upgrade pip
pip install -e . || { echo -e "${RED}❌ Failed to install Python dependencies${NC}"; exit 1; }
echo -e "${GREEN}✅ Python dependencies installed${NC}"
echo ""

# Install web dependencies (skip if disk space is low)
echo "📦 Installing web dashboard dependencies..."
cd web
if npm install 2>&1 | grep -q "ENOSPC"; then
    echo -e "${YELLOW}⚠️  Low disk space detected. Clearing npm cache...${NC}"
    npm cache clean --force
    npm install || { echo -e "${RED}❌ Failed to install web dependencies${NC}"; cd ..; exit 1; }
fi
cd ..
echo -e "${GREEN}✅ Web dependencies installed${NC}"
echo ""

# Create .env files
echo "⚙️  Setting up configuration files..."

if [ ! -f .env ]; then
    cp .env.example .env
    echo -e "${GREEN}✅ Created .env file${NC}"
    echo -e "${YELLOW}⚠️  Please edit .env and add your API keys${NC}"
else
    echo -e "${YELLOW}⚠️  .env file already exists, skipping${NC}"
fi

if [ ! -f web/.env.local ]; then
    cp web/.env.local.example web/.env.local
    echo -e "${GREEN}✅ Created web/.env.local file${NC}"
    echo -e "${YELLOW}⚠️  Please edit web/.env.local and add your Supabase credentials${NC}"
else
    echo -e "${YELLOW}⚠️  web/.env.local file already exists, skipping${NC}"
fi

echo ""
echo "✨ Installation complete!"
echo ""
echo "📚 Next steps:"
echo ""
echo "1. Setup Supabase:"
echo "   - Create account at https://supabase.com"
echo "   - Create new project"
echo "   - Run SQL from supabase/schema.sql in SQL Editor"
echo "   - Get credentials from Project Settings → API"
echo ""
echo "2. Get AI API Key (choose one):"
echo "   - Gemini: https://makersuite.google.com/app/apikey"
echo "   - OpenAI: https://platform.openai.com/api-keys"
echo ""
echo "3. Configure environment:"
echo "   nano .env          # Add AI API key"
echo "   nano web/.env.local  # Add Supabase credentials"
echo ""
echo "4. Enable Google Auth in Supabase:"
echo "   - Go to Authentication → Providers"
echo "   - Enable Google provider"
echo "   - Add OAuth credentials from Google Cloud Console"
echo ""
echo "5. Start the dashboard:"
echo "   cd web && npm run dev"
echo ""
echo "6. Sign in and promote to admin:"
echo "   - Visit http://localhost:3000"
echo "   - Sign in with Google"
echo "   - Run SQL: UPDATE profiles SET role='admin', status='approved' WHERE email='your@email.com';"
echo ""
echo "7. Test the CLI:"
echo "   codesentry scan /path/to/your/code"
echo ""
echo "📖 Full documentation: QUICKSTART.md"
echo ""
echo -e "${GREEN}Happy code reviewing! 🎉${NC}"
