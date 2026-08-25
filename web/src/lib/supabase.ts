import { createClient } from '@supabase/supabase-js'

const supabaseUrl = process.env.NEXT_PUBLIC_SUPABASE_URL!
const supabaseAnonKey = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY!

export const supabase = createClient(supabaseUrl, supabaseAnonKey)

export interface Profile {
  user_id: string
  email: string
  full_name: string | null
  avatar_url: string | null
  role: 'user' | 'admin'
  status: 'pending' | 'approved' | 'suspended'
  scan_quota_per_day: number
  scans_used_today: number
  approved_by: string | null
  approved_at: string | null
  created_at: string
  updated_at: string
}

export interface ScanJob {
  id: string
  user_id: string
  repository_url: string
  pr_number: number | null
  status: 'queued' | 'running' | 'completed' | 'failed'
  findings_count: number
  critical_count: number
  high_count: number
  medium_count: number
  low_count: number
  duration_ms: number | null
  error: string | null
  created_at: string
  completed_at: string | null
}

export interface Finding {
  id: string
  scan_id: string
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info'
  category: string
  rule_id: string
  file_path: string
  line_start: number | null
  line_end: number | null
  title: string
  description: string
  recommendation: string
  confidence: number
  fingerprint: string
  status: 'open' | 'resolved' | 'false_positive' | 'ignored'
  created_at: string
}

export async function getProfile(userId: string): Promise<Profile | null> {
  const { data, error } = await supabase
    .from('profiles')
    .select('*')
    .eq('user_id', userId)
    .single()

  if (error) {
    console.error('Error fetching profile:', error)
    return null
  }

  return data
}

export async function getUserScans(userId: string, limit = 10): Promise<ScanJob[]> {
  const { data, error } = await supabase
    .from('scans')
    .select('*')
    .eq('user_id', userId)
    .order('created_at', { ascending: false })
    .limit(limit)

  if (error) {
    console.error('Error fetching scans:', error)
    return []
  }

  return data || []
}

export async function getScanFindings(scanId: string): Promise<Finding[]> {
  const { data, error } = await supabase
    .from('findings')
    .select('*')
    .eq('scan_id', scanId)
    .order('severity', { ascending: true })

  if (error) {
    console.error('Error fetching findings:', error)
    return []
  }

  return data || []
}

export async function updateFindingStatus(
  findingId: string,
  status: Finding['status']
): Promise<boolean> {
  const { error } = await supabase
    .from('findings')
    .update({ status })
    .eq('id', findingId)

  if (error) {
    console.error('Error updating finding:', error)
    return false
  }

  return true
}
