import { createRouteHandlerClient } from '@supabase/auth-helpers-nextjs'
import { cookies } from 'next/headers'
import { NextResponse } from 'next/server'

export async function POST(request: Request) {
  const cookieStore = cookies()
  const supabase = createRouteHandlerClient({ cookies: () => cookieStore })

  // Check authentication
  const {
    data: { session },
  } = await supabase.auth.getSession()

  if (!session) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }

  // Get user profile and check approval status
  const { data: profile } = await supabase
    .from('profiles')
    .select('*')
    .eq('user_id', session.user.id)
    .single()

  if (!profile) {
    return NextResponse.json({ error: 'Profile not found' }, { status: 404 })
  }

  if (profile.status !== 'approved') {
    return NextResponse.json(
      {
        error: 'Access denied',
        message: 'Your account is pending admin approval. Please wait for approval to scan repositories.',
        status: profile.status,
      },
      { status: 403 }
    )
  }

  // Check quota
  const { data: canScan } = await supabase.rpc('can_user_scan', {
    p_user_id: session.user.id,
  })

  if (!canScan) {
    return NextResponse.json(
      {
        error: 'Quota exceeded',
        message: `Daily scan quota (${profile.scan_quota_per_day}) reached. Resets at midnight.`,
        quota: profile.scan_quota_per_day,
        used: profile.scans_used_today,
      },
      { status: 429 }
    )
  }

  // Parse request body
  const body = await request.json()
  const { repository_url, pr_number } = body

  if (!repository_url) {
    return NextResponse.json({ error: 'repository_url is required' }, { status: 400 })
  }

  // Create scan record
  const { data: scan, error: scanError } = await supabase
    .from('scans')
    .insert({
      user_id: session.user.id,
      repository_url,
      pr_number: pr_number || null,
      status: 'queued',
    })
    .select()
    .single()

  if (scanError) {
    console.error('Failed to create scan:', scanError)
    return NextResponse.json({ error: 'Failed to create scan' }, { status: 500 })
  }

  // Increment scan count
  await supabase.rpc('increment_scan_count', { p_user_id: session.user.id })

  // Create audit log
  await supabase.from('audit_logs').insert({
    user_id: session.user.id,
    action: 'scan.created',
    resource_type: 'scan',
    resource_id: scan.id,
    details: { repository_url, pr_number },
  })

  // Return scan ID - frontend will poll for status
  return NextResponse.json({
    scan_id: scan.id,
    status: 'queued',
    message: 'Scan queued. Use CLI to execute: codesentry scan --scan-id ' + scan.id,
  })
}
