-- ============================================================================
-- CodeSentinel AI - Supabase Database Schema
-- ============================================================================
-- This schema implements a simplified, serverless architecture:
-- - No Redis/worker queues (direct execution)
-- - Admin approval gating
-- - Scan quotas per user
-- - MCP-based GitHub integration
-- ============================================================================

-- Enable UUID extension
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- ============================================================================
-- PROFILES TABLE
-- ============================================================================
-- Extended user information with admin approval and quotas
-- RLS: Users can only see their own profile, admins see all

CREATE TABLE IF NOT EXISTS public.profiles (
    user_id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    full_name TEXT,
    avatar_url TEXT,
    
    -- Role and access control
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'suspended')),
    
    -- Approval tracking
    approved_by UUID REFERENCES auth.users(id),
    approved_at TIMESTAMPTZ,
    
    -- Quotas (daily limits)
    scan_quota_per_day INT NOT NULL DEFAULT 10,
    scans_used_today INT NOT NULL DEFAULT 0,
    quota_reset_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_DATE,
    
    -- GitHub MCP connection (optional, user can use CLI with own GitHub token)
    github_mcp_connected BOOLEAN DEFAULT FALSE,
    github_username TEXT,
    
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- RLS Policies for profiles
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view own profile"
    ON public.profiles FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can update own profile"
    ON public.profiles FOR UPDATE
    USING (auth.uid() = user_id);

CREATE POLICY "Admins can view all profiles"
    ON public.profiles FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.profiles
            WHERE user_id = auth.uid() AND role = 'admin'
        )
    );

CREATE POLICY "Admins can update user status"
    ON public.profiles FOR UPDATE
    USING (
        EXISTS (
            SELECT 1 FROM public.profiles
            WHERE user_id = auth.uid() AND role = 'admin'
        )
    );

-- Trigger: Auto-create profile on user signup
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO public.profiles (user_id, email, full_name, avatar_url)
    VALUES (
        NEW.id,
        NEW.email,
        NEW.raw_user_meta_data->>'full_name',
        NEW.raw_user_meta_data->>'avatar_url'
    );
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

DROP TRIGGER IF EXISTS on_auth_user_created ON auth.users;
CREATE TRIGGER on_auth_user_created
    AFTER INSERT ON auth.users
    FOR EACH ROW EXECUTE FUNCTION public.handle_new_user();

-- Trigger: Reset daily quota at midnight
CREATE OR REPLACE FUNCTION public.reset_daily_quotas()
RETURNS void AS $$
BEGIN
    UPDATE public.profiles
    SET 
        scans_used_today = 0,
        quota_reset_at = CURRENT_DATE
    WHERE quota_reset_at < CURRENT_DATE;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- Trigger: Update updated_at on profile change
CREATE OR REPLACE FUNCTION public.update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS profiles_updated_at ON public.profiles;
CREATE TRIGGER profiles_updated_at
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW EXECUTE FUNCTION public.update_updated_at();

-- ============================================================================
-- SCANS TABLE
-- ============================================================================
-- Each scan represents a code review job (CLI or dashboard initiated)

CREATE TABLE IF NOT EXISTS public.scans (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID NOT NULL REFERENCES public.profiles(user_id) ON DELETE CASCADE,
    
    -- Scan target
    repository_url TEXT NOT NULL,
    pr_number INT, -- NULL for full repository scan
    ref TEXT DEFAULT 'HEAD', -- Git ref to scan
    
    -- Execution status
    status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    
    -- Results summary
    findings_count INT DEFAULT 0,
    critical_count INT DEFAULT 0,
    high_count INT DEFAULT 0,
    medium_count INT DEFAULT 0,
    low_count INT DEFAULT 0,
    info_count INT DEFAULT 0,
    
    -- Performance metrics
    duration_ms INT,
    
    -- Error tracking
    error TEXT,
    
    -- Output formats (JSON stored in Supabase Storage or inline)
    report_json_url TEXT, -- URL to JSON report
    report_sarif_url TEXT, -- URL to SARIF report
    report_markdown TEXT, -- Inline markdown for quick view
    
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    
    -- Indexes for common queries
    CONSTRAINT unique_scan_per_user_repo_pr UNIQUE (user_id, repository_url, pr_number, created_at)
);

-- RLS Policies for scans
ALTER TABLE public.scans ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view own scans"
    ON public.scans FOR SELECT
    USING (auth.uid() = user_id);

CREATE POLICY "Users can insert own scans"
    ON public.scans FOR INSERT
    WITH CHECK (auth.uid() = user_id);

CREATE POLICY "Admins can view all scans"
    ON public.scans FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.profiles
            WHERE user_id = auth.uid() AND role = 'admin'
        )
    );

-- Indexes
CREATE INDEX idx_scans_user_id ON public.scans(user_id);
CREATE INDEX idx_scans_status ON public.scans(status);
CREATE INDEX idx_scans_created_at ON public.scans(created_at DESC);
CREATE INDEX idx_scans_repository ON public.scans(repository_url);

-- ============================================================================
-- FINDINGS TABLE
-- ============================================================================
-- Individual security/quality findings from a scan

CREATE TABLE IF NOT EXISTS public.findings (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    scan_id UUID NOT NULL REFERENCES public.scans(id) ON DELETE CASCADE,
    
    -- Finding classification
    severity TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low', 'info')),
    category TEXT NOT NULL, -- e.g., 'security', 'correctness', 'performance'
    rule_id TEXT NOT NULL, -- e.g., 'secrets.hardcoded-api-key'
    
    -- Location
    file_path TEXT NOT NULL,
    line_start INT,
    line_end INT,
    
    -- Details
    title TEXT NOT NULL,
    description TEXT,
    recommendation TEXT,
    
    -- Confidence and status
    confidence FLOAT CHECK (confidence >= 0 AND confidence <= 1),
    fingerprint TEXT NOT NULL, -- SHA-256/12 for deduplication
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'false_positive', 'ignored')),
    
    -- User feedback
    resolved_by UUID REFERENCES auth.users(id),
    resolved_at TIMESTAMPTZ,
    resolution_note TEXT,
    
    -- Timestamps
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    
    -- Unique constraint: One finding per scan+fingerprint
    CONSTRAINT unique_finding_per_scan UNIQUE (scan_id, fingerprint)
);

-- RLS Policies for findings
ALTER TABLE public.findings ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Users can view findings from own scans"
    ON public.findings FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.scans
            WHERE scans.id = findings.scan_id
            AND scans.user_id = auth.uid()
        )
    );

CREATE POLICY "Users can update findings from own scans"
    ON public.findings FOR UPDATE
    USING (
        EXISTS (
            SELECT 1 FROM public.scans
            WHERE scans.id = findings.scan_id
            AND scans.user_id = auth.uid()
        )
    );

CREATE POLICY "Admins can view all findings"
    ON public.findings FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.profiles
            WHERE user_id = auth.uid() AND role = 'admin'
        )
    );

-- Indexes
CREATE INDEX idx_findings_scan_id ON public.findings(scan_id);
CREATE INDEX idx_findings_severity ON public.findings(severity);
CREATE INDEX idx_findings_status ON public.findings(status);
CREATE INDEX idx_findings_fingerprint ON public.findings(fingerprint);

-- ============================================================================
-- AUDIT LOG TABLE
-- ============================================================================
-- Security audit trail for admin actions

CREATE TABLE IF NOT EXISTS public.audit_logs (
    id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
    user_id UUID REFERENCES auth.users(id),
    action TEXT NOT NULL, -- e.g., 'user.approved', 'user.suspended', 'scan.created'
    resource_type TEXT, -- e.g., 'profile', 'scan', 'finding'
    resource_id UUID,
    details JSONB, -- Additional context
    ip_address TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- RLS: Only admins can view audit logs
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

CREATE POLICY "Admins can view audit logs"
    ON public.audit_logs FOR SELECT
    USING (
        EXISTS (
            SELECT 1 FROM public.profiles
            WHERE user_id = auth.uid() AND role = 'admin'
        )
    );

-- Index
CREATE INDEX idx_audit_logs_user_id ON public.audit_logs(user_id);
CREATE INDEX idx_audit_logs_created_at ON public.audit_logs(created_at DESC);
CREATE INDEX idx_audit_logs_action ON public.audit_logs(action);

-- ============================================================================
-- HELPER FUNCTIONS
-- ============================================================================

-- Function: Check if user has scan quota remaining
CREATE OR REPLACE FUNCTION public.can_user_scan(p_user_id UUID)
RETURNS BOOLEAN AS $$
DECLARE
    v_status TEXT;
    v_scans_used INT;
    v_quota INT;
    v_reset_at DATE;
BEGIN
    SELECT status, scans_used_today, scan_quota_per_day, quota_reset_at
    INTO v_status, v_scans_used, v_quota, v_reset_at
    FROM public.profiles
    WHERE user_id = p_user_id;
    
    -- User must be approved
    IF v_status != 'approved' THEN
        RETURN FALSE;
    END IF;
    
    -- Reset quota if needed
    IF v_reset_at < CURRENT_DATE THEN
        UPDATE public.profiles
        SET scans_used_today = 0, quota_reset_at = CURRENT_DATE
        WHERE user_id = p_user_id;
        v_scans_used := 0;
    END IF;
    
    -- Check quota
    RETURN v_scans_used < v_quota;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- Function: Increment user's scan count
CREATE OR REPLACE FUNCTION public.increment_scan_count(p_user_id UUID)
RETURNS void AS $$
BEGIN
    UPDATE public.profiles
    SET scans_used_today = scans_used_today + 1
    WHERE user_id = p_user_id;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- Function: Get dashboard stats for user
CREATE OR REPLACE FUNCTION public.get_dashboard_stats(p_user_id UUID)
RETURNS JSON AS $$
DECLARE
    v_stats JSON;
BEGIN
    SELECT json_build_object(
        'total_scans', COUNT(*),
        'total_findings', COALESCE(SUM(findings_count), 0),
        'critical_findings', COALESCE(SUM(critical_count), 0),
        'high_findings', COALESCE(SUM(high_count), 0),
        'avg_duration_ms', COALESCE(AVG(duration_ms), 0),
        'scans_today', COUNT(*) FILTER (WHERE created_at::date = CURRENT_DATE),
        'quota_remaining', (
            SELECT scan_quota_per_day - scans_used_today
            FROM public.profiles
            WHERE user_id = p_user_id
        )
    ) INTO v_stats
    FROM public.scans
    WHERE user_id = p_user_id
    AND status = 'completed';
    
    RETURN v_stats;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER;

-- ============================================================================
-- INITIAL ADMIN SETUP
-- ============================================================================
-- After running this schema, promote your first user to admin:
--
-- UPDATE public.profiles
-- SET role = 'admin', status = 'approved'
-- WHERE email = 'your-email@example.com';
--
-- Then that admin can approve other users from the dashboard.
-- ============================================================================
