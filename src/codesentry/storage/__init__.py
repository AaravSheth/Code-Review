"""Persistence via Supabase (PostgREST)."""

from codesentry.storage.supabase import SupabaseClient, SupabaseError, get_supabase

__all__ = ["SupabaseClient", "SupabaseError", "get_supabase"]
