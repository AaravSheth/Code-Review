import { createRouteHandlerClient } from '@supabase/auth-helpers-nextjs'
import { cookies } from 'next/headers'
import { NextResponse } from 'next/server'

export async function POST(
  request: Request,
  { params }: { params: Promise<{ id: string }> }
) {
  const { id } = await params
  const cookieStore = cookies()
  const supabase = createRouteHandlerClient({ cookies: () => cookieStore })

  const {
    data: { session },
  } = await supabase.auth.getSession()

  if (!session) {
    return NextResponse.json({ error: 'Unauthorized' }, { status: 401 })
  }

  // Check if user is admin
  const { data: adminProfile } = await supabase
    .from('profiles')
    .select('role')
    .eq('user_id', session.user.id)
    .single()

  if (!adminProfile || adminProfile.role !== 'admin') {
    return NextResponse.json({ error: 'Forbidden' }, { status: 403 })
  }

  // Approve user
  const { data: profile, error } = await supabase
    .from('profiles')
    .update({
      status: 'approved',
      approved_by: session.user.id,
      approved_at: new Date().toISOString(),
    })
    .eq('user_id', id)
    .select()
    .single()

  if (error) {
    return NextResponse.json({ error: 'Failed to approve user' }, { status: 500 })
  }

  // Create audit log
  await supabase.from('audit_logs').insert({
    user_id: session.user.id,
    action: 'user.approved',
    resource_type: 'profile',
    resource_id: id,
    details: { approved_user_email: profile.email },
  })

  return NextResponse.json({ profile, message: 'User approved successfully' })
}
