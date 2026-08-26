/** GET /api/scans — the signed-in user's scans, newest first. */

import { NextResponse } from 'next/server'
import { requireUser } from '@/lib/auth'

export const dynamic = 'force-dynamic'

export async function GET(request: Request) {
  const auth = await requireUser({ requireApproved: false })
  if (!auth.ok) return auth.response
  const { supabase, userId } = auth

  const url = new URL(request.url)
  const limit = Math.min(100, Math.max(1, Number(url.searchParams.get('limit') ?? 20)))
  const status = url.searchParams.get('status')
  const repo = url.searchParams.get('repo')

  let query = supabase
    .from('scans')
    .select('*')
    .eq('user_id', userId)
    .order('created_at', { ascending: false })
    .limit(limit)

  if (status) query = query.eq('status', status)
  if (repo) query = query.eq('repository_url', repo)

  const { data, error } = await query

  if (error) {
    return NextResponse.json(
      { error: 'Could not load scans', message: error.message },
      { status: 500 }
    )
  }

  return NextResponse.json({ scans: data ?? [] })
}
