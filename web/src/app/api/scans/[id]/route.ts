import { createRouteHandlerClient } from '@supabase/auth-helpers-nextjs'
import { cookies } from 'next/headers'
import { NextResponse } from 'next/server'

export async function GET(request: Request, { params }: { params: Promise<{ id: string }> }) {
  const cookieStore = cookies()
  const supabase = createRouteHandlerClient({ cookies: () => cookieStore })

  const {
    data: { session },
  } = await supabase.auth.getSession()

  if (!session) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }

  const resolvedParams = await params

  // Fetch scan with findings
  const { data: scan, error: scanError } = await supabase
    .from('scans')
    .select('*')
    .eq('id', resolvedParams.id)
    .eq('user_id', session.user.id)
    .single()

  if (scanError || !scan) {
    return NextResponse.json({ error: 'Scan not found' }, { status: 404 })
  }

  // Fetch findings
  const { data: findings } = await supabase
    .from('findings')
    .select('*')
    .eq('scan_id', resolvedParams.id)
    .order('severity', { ascending: true })

  return NextResponse.json({
    scan,
    findings: findings || [],
  })
}
