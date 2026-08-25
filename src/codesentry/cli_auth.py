"""CLI Authentication for CodeSentinel AI.

Ensures only approved users can use the CLI by verifying against Supabase.
"""

import os
import json
from pathlib import Path
from typing import Optional

from supabase import create_client


def get_auth_file_path() -> Path:
    """Get the path to the CLI auth cache file."""
    home = Path.home()
    config_dir = home / ".codesentry"
    config_dir.mkdir(exist_ok=True)
    return config_dir / "auth.json"


def load_cached_auth() -> Optional[dict]:
    """Load cached auth credentials."""
    auth_file = get_auth_file_path()
    if not auth_file.exists():
        return None
    
    try:
        with open(auth_file) as f:
            return json.load(f)
    except Exception:
        return None


def save_cached_auth(auth_data: dict) -> None:
    """Save auth credentials to cache."""
    auth_file = get_auth_file_path()
    with open(auth_file, 'w') as f:
        json.dump(auth_data, f)
    # Restrict permissions
    auth_file.chmod(0o600)


def verify_cli_access(email: str, api_key: str) -> bool:
    """Verify user has CLI access via Supabase.
    
    Args:
        email: User's email
        api_key: User's API key (Supabase anon key or personal token)
        
    Returns:
        True if user is approved, False otherwise
    """
    supabase_url = os.getenv("NEXT_PUBLIC_SUPABASE_URL")
    if not supabase_url:
        print("❌ NEXT_PUBLIC_SUPABASE_URL not set. Configure environment variables.")
        return False
    
    try:
        # Create Supabase client with user's API key
        supabase = create_client(supabase_url, api_key)
        
        # Check if user is approved
        response = supabase.table("profiles").select("*").eq("email", email).single().execute()
        
        if not response.data:
            print(f"❌ User not found: {email}")
            return False
        
        user = response.data
        
        # Check status
        if user["status"] != "approved":
            print(f"❌ User not approved. Status: {user['status']}")
            if user["status"] == "pending":
                print("   Admin must approve your account first.")
            elif user["status"] == "suspended":
                print("   Your account has been suspended.")
            return False
        
        # Check quota
        if user["scans_used_today"] >= user["scan_quota_per_day"]:
            print(f"❌ Daily quota exceeded: {user['scans_used_today']}/{user['scan_quota_per_day']}")
            print("   Try again tomorrow or contact admin for increase.")
            return False
        
        print(f"✅ Access granted: {email}")
        return True
        
    except Exception as e:
        print(f"❌ Failed to verify access: {str(e)}")
        return False


def require_cli_auth() -> dict:
    """Require user to authenticate for CLI access.
    
    Returns:
        Dict with email and credentials
        
    Raises:
        SystemExit if auth fails
    """
    print("\n🔐 CodeSentinel AI - CLI Authentication")
    print("=" * 50)
    
    # Check for cached auth
    cached = load_cached_auth()
    if cached:
        print("Using cached credentials...")
        if verify_cli_access(cached["email"], cached["api_key"]):
            return cached
        else:
            print("Cached credentials invalid, please re-authenticate.\n")
    
    # Get email
    email = input("Email: ").strip()
    
    # Get API key (Supabase anon key)
    print("\nGet your API key from Supabase:")
    print("1. Go to supabase.com → Your Project")
    print("2. Settings → API → Copy 'anon public' key")
    api_key = input("\nAPI Key: ").strip()
    
    # Verify access
    if not verify_cli_access(email, api_key):
        print("\n❌ Authentication failed. Cannot proceed.")
        raise SystemExit(1)
    
    # Cache credentials
    save_cached_auth({"email": email, "api_key": api_key})
    print("✅ Credentials cached for next time.\n")
    
    return {"email": email, "api_key": api_key}


def clear_cached_auth() -> None:
    """Clear cached auth credentials."""
    auth_file = get_auth_file_path()
    if auth_file.exists():
        auth_file.unlink()
        print("✅ Cached credentials cleared.")


def get_user_email() -> str:
    """Get authenticated user's email."""
    cached = load_cached_auth()
    if cached:
        return cached["email"]
    
    auth = require_cli_auth()
    return auth["email"]
