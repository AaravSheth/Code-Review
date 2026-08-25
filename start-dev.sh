#!/bin/bash

# Start Development Server
# Run this to start the web dashboard

echo "🚀 Starting CodeSentinel AI Development Server"
echo "=============================================="
echo ""

# Check if we're in the right directory
if [ ! -f "web/package.json" ]; then
    echo "❌ Error: web/package.json not found"
    echo "   Please run this script from the project root directory"
    exit 1
fi

# Check if node_modules exists
if [ ! -d "web/node_modules" ]; then
    echo "📦 node_modules not found. Installing dependencies..."
    cd web
    npm install || { echo "❌ npm install failed"; exit 1; }
    cd ..
fi

# Check if .env.local exists
if [ ! -f "web/.env.local" ]; then
    echo "⚠️  web/.env.local not found!"
    echo ""
    echo "Creating from template..."
    cp web/.env.local.example web/.env.local
    echo ""
    echo "✅ Created web/.env.local"
    echo ""
    echo "⚠️  IMPORTANT: Edit web/.env.local and add your Supabase credentials!"
    echo "   1. Open: nano web/.env.local"
    echo "   2. Add your Supabase URL and keys"
    echo "   3. Save and run this script again"
    echo ""
    exit 1
fi

# Clear cache
echo "🧹 Clearing Next.js cache..."
rm -rf web/.next

# Start server
echo ""
echo "✨ Starting development server..."
echo ""
echo "📍 Locations:"
echo "   - Login:     http://localhost:3000/login"
echo "   - Dashboard: http://localhost:3000/dashboard"
echo "   - Home:      http://localhost:3000"
echo ""
echo "💡 Press Ctrl+C to stop"
echo ""
echo "----------------------------------------"
echo ""

cd web
npm run dev
