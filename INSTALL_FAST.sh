#!/bin/bash

echo "🚀 FAST INSTALL - CodeSentinel AI"
echo "=================================="
echo ""

cd web

# Clear any stuck npm processes
echo "🧹 Cleaning up..."
pkill -f npm || true
rm -rf node_modules package-lock.json .next

# Try installing with yarn if available (faster)
if command -v yarn &> /dev/null; then
    echo "📦 Installing with yarn (faster)..."
    yarn install
else
    echo "📦 Installing with npm..."
    npm install --no-audit --no-fund --legacy-peer-deps
fi

echo ""
echo "✅ Installation complete!"
echo ""
echo "🚀 Starting development server..."
npm run dev
