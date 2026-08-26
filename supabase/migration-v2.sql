-- ============================================================================
-- CodeSentinel AI - Schema v2 (run AFTER schema.sql)
-- ============================================================================
-- Fixes three blocking bugs and adds columns the app needs:
--   1. RLS infinite recursion: policies on `profiles` that SELECT from
--      `profiles` make Postgres error with 42P17. Replaced with a
--      SECURITY DEFINER helper that bypasses RLS for the role lookup.
--   2. Missing write policies: `findings` had no INSERT policy and `scans`
--      had no UPDATE policy, so scan results could never be persisted.
--   3. Admin approval from the dashboard needs an UPDATE policy that
--      actually resolves without recursion.
-- Safe to re-run.
-- ============================================================================

-- ---------------------------------------------------------------------------
-- 1. Admin check helper (SECURITY DEFINER = runs as owner, bypasses RLS)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.is_admin(p_user_id UUID DEFAULT auth.uid())
RETURNS BOOLEAN
LANGUAGE sql
SECURITY DEFINER
SET search_path = public
STABLE
AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE user_id = p_user_id AND role = 'admin'
    );
$$;

-- ---------------------------------------------------------------------------
-- 2. New columns
-- ---------------------------------------------------------------------------
ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS github_token TEXT,
    ADD COLUMN IF NOT EXISTS ai_provider TEXT DEFAULT 'gemini',
    ADD COLUMN IF NOT EXISTS notify_on_critical BOOLEAN DEFAULT TRUE;

ALTER TABLE public.scans
    ADD COLUMN IF NOT EXISTS pr_title TEXT,
    ADD COLUMN IF NOT EXISTS head_sha TEXT,
    ADD COLUMN IF NOT EXISTS files_analysed INT DEFAULT 0,
    ADD COLUMN IF NOT EXISTS risk_score INT DEFAULT 0,
    ADD COLUMN IF NOT EXISTS grade TEXT,
    ADD COLUMN IF NOT EXISTS ai_summary TEXT,
    ADD COLUMN IF NOT EXISTS ai_provider TEXT,
    ADD COLUMN IF NOT EXISTS source TEXT DEFAULT 'web';

ALTER TABLE public.findings
    ADD COLUMN IF NOT EXISTS evidence TEXT,
    ADD COLUMN IF NOT EXISTS cwe TEXT,
    ADD COLUMN IF NOT EXISTS source TEXT DEFAULT 'pattern';

-- The old unique constraint included created_at, which made it useless as a
-- guard and blocked nothing. Drop it: repeat scans of the same repo are valid.
ALTER TABLE public.scans
    DROP CONSTRAINT IF EXISTS unique_scan_per_user_repo_pr;

-- ---------------------------------------------------------------------------
-- 3. PROFILES policies (recursion-free)
-- ---------------------------------------------------------------------------
DROP POLICY IF EXISTS "Users can view own profile"      ON public.profiles;
DROP POLICY IF EXISTS "Users can update own profile"    ON public.profiles;
DROP POLICY IF EXISTS "Admins can view all profiles"    ON public.profiles;
DROP POLICY IF EXISTS "Admins can update user status"   ON public.profiles;
DROP POLICY IF EXISTS "profiles_select"                 ON public.profiles;
DROP POLICY IF EXISTS "profiles_update"                 ON public.profiles;

CREATE POLICY "profiles_select" ON public.profiles
    FOR SELECT USING (auth.uid() = user_id OR public.is_admin());

CREATE POLICY "profiles_update" ON public.profiles
    FOR UPDATE USING (auth.uid() = user_id OR public.is_admin());

-- ---------------------------------------------------------------------------
-- 4. SCANS policies (adds the missing UPDATE + DELETE)
-- ---------------------------------------------------------------------------
DROP POLICY IF EXISTS "Users can view own scans"   ON public.scans;
DROP POLICY IF EXISTS "Users can insert own scans" ON public.scans;
DROP POLICY IF EXISTS "Admins can view all scans"  ON public.scans;
DROP POLICY IF EXISTS "scans_select" ON public.scans;
DROP POLICY IF EXISTS "scans_insert" ON public.scans;
DROP POLICY IF EXISTS "scans_update" ON public.scans;
DROP POLICY IF EXISTS "scans_delete" ON public.scans;

CREATE POLICY "scans_select" ON public.scans
    FOR SELECT USING (auth.uid() = user_id OR public.is_admin());

CREATE POLICY "scans_insert" ON public.scans
    FOR INSERT WITH CHECK (auth.uid() = user_id);

CREATE POLICY "scans_update" ON public.scans
    FOR UPDATE USING (auth.uid() = user_id);

CREATE POLICY "scans_delete" ON public.scans
    FOR DELETE USING (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 5. FINDINGS policies (adds the missing INSERT — this is why results vanished)
-- ---------------------------------------------------------------------------
DROP POLICY IF EXISTS "Users can view findings from own scans"   ON public.findings;
DROP POLICY IF EXISTS "Users can update findings from own scans" ON public.findings;
DROP POLICY IF EXISTS "Admins can view all findings"             ON public.findings;
DROP POLICY IF EXISTS "findings_select" ON public.findings;
DROP POLICY IF EXISTS "findings_insert" ON public.findings;
DROP POLICY IF EXISTS "findings_update" ON public.findings;

CREATE POLICY "findings_select" ON public.findings
    FOR SELECT USING (
        public.is_admin() OR EXISTS (
            SELECT 1 FROM public.scans
            WHERE scans.id = findings.scan_id AND scans.user_id = auth.uid()
        )
    );

CREATE POLICY "findings_insert" ON public.findings
    FOR INSERT WITH CHECK (
        EXISTS (
            SELECT 1 FROM public.scans
            WHERE scans.id = findings.scan_id AND scans.user_id = auth.uid()
        )
    );

CREATE POLICY "findings_update" ON public.findings
    FOR UPDATE USING (
        EXISTS (
            SELECT 1 FROM public.scans
            WHERE scans.id = findings.scan_id AND scans.user_id = auth.uid()
        )
    );

-- ---------------------------------------------------------------------------
-- 6. AUDIT LOG: users need INSERT so the app can record their own actions
-- ---------------------------------------------------------------------------
DROP POLICY IF EXISTS "Admins can view audit logs" ON public.audit_logs;
DROP POLICY IF EXISTS "audit_select" ON public.audit_logs;
DROP POLICY IF EXISTS "audit_insert" ON public.audit_logs;

CREATE POLICY "audit_select" ON public.audit_logs
    FOR SELECT USING (auth.uid() = user_id OR public.is_admin());

CREATE POLICY "audit_insert" ON public.audit_logs
    FOR INSERT WITH CHECK (auth.uid() = user_id);

-- ---------------------------------------------------------------------------
-- 7. Admin view of every user, with scan counts. SECURITY DEFINER so the
--    dashboard can list pending signups without per-row RLS round trips.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_list_users()
RETURNS TABLE (
    user_id UUID,
    email TEXT,
    full_name TEXT,
    avatar_url TEXT,
    role TEXT,
    status TEXT,
    scan_quota_per_day INT,
    scans_used_today INT,
    created_at TIMESTAMPTZ,
    approved_at TIMESTAMPTZ,
    total_scans BIGINT
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'forbidden';
    END IF;

    RETURN QUERY
    SELECT p.user_id, p.email, p.full_name, p.avatar_url, p.role, p.status,
           p.scan_quota_per_day, p.scans_used_today, p.created_at, p.approved_at,
           COUNT(s.id) AS total_scans
    FROM public.profiles p
    LEFT JOIN public.scans s ON s.user_id = p.user_id
    GROUP BY p.user_id, p.email, p.full_name, p.avatar_url, p.role, p.status,
             p.scan_quota_per_day, p.scans_used_today, p.created_at, p.approved_at
    ORDER BY
        CASE p.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
        p.created_at DESC;
END;
$$;

-- ---------------------------------------------------------------------------
-- 8. Admin action: set a user's status / role / quota in one call
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.admin_set_user(
    p_target UUID,
    p_status TEXT DEFAULT NULL,
    p_role   TEXT DEFAULT NULL,
    p_quota  INT  DEFAULT NULL
)
RETURNS JSON
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_row public.profiles;
BEGIN
    IF NOT public.is_admin() THEN
        RAISE EXCEPTION 'forbidden';
    END IF;

    IF p_target = auth.uid() AND p_status IS NOT NULL AND p_status <> 'approved' THEN
        RAISE EXCEPTION 'cannot revoke your own access';
    END IF;

    UPDATE public.profiles SET
        status             = COALESCE(p_status, status),
        role               = COALESCE(p_role, role),
        scan_quota_per_day = COALESCE(p_quota, scan_quota_per_day),
        approved_at        = CASE WHEN p_status = 'approved' THEN NOW() ELSE approved_at END,
        approved_by        = CASE WHEN p_status = 'approved' THEN auth.uid() ELSE approved_by END
    WHERE user_id = p_target
    RETURNING * INTO v_row;

    INSERT INTO public.audit_logs (user_id, action, resource_type, resource_id, details)
    VALUES (
        auth.uid(),
        'user.' || COALESCE(p_status, p_role, 'updated'),
        'profile',
        p_target,
        json_build_object('email', v_row.email, 'status', v_row.status, 'role', v_row.role)
    );

    RETURN json_build_object('user_id', v_row.user_id, 'status', v_row.status, 'role', v_row.role);
END;
$$;

-- ---------------------------------------------------------------------------
-- 9. Stats function: original only counted 'completed' scans, so a fresh
--    account showed zeros forever. Now counts all scans + real quota.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.get_dashboard_stats(p_user_id UUID)
RETURNS JSON
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_stats JSON;
BEGIN
    SELECT json_build_object(
        'total_scans',       COUNT(*),
        'total_findings',    COALESCE(SUM(findings_count), 0),
        'critical_findings', COALESCE(SUM(critical_count), 0),
        'high_findings',     COALESCE(SUM(high_count), 0),
        'medium_findings',   COALESCE(SUM(medium_count), 0),
        'low_findings',      COALESCE(SUM(low_count), 0),
        'avg_duration_ms',   COALESCE(AVG(duration_ms) FILTER (WHERE status = 'completed'), 0),
        'scans_today',       COUNT(*) FILTER (WHERE created_at::date = CURRENT_DATE),
        'repos_scanned',     COUNT(DISTINCT repository_url),
        'quota_remaining',   GREATEST(0, (
            SELECT scan_quota_per_day - scans_used_today
            FROM public.profiles WHERE user_id = p_user_id
        )),
        'quota_total',       (SELECT scan_quota_per_day FROM public.profiles WHERE user_id = p_user_id)
    ) INTO v_stats
    FROM public.scans
    WHERE user_id = p_user_id;

    RETURN v_stats;
END;
$$;

-- ---------------------------------------------------------------------------
-- 10. Bootstrap the first admin.
-- ---------------------------------------------------------------------------
UPDATE public.profiles
SET role = 'admin', status = 'approved', approved_at = NOW(), approved_by = user_id
WHERE email = 'ravihbhatt05@gmail.com';

-- Auto-promote that address even if the account is created later.
CREATE OR REPLACE FUNCTION public.handle_new_user()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    INSERT INTO public.profiles (user_id, email, full_name, avatar_url, role, status, approved_at)
    VALUES (
        NEW.id,
        NEW.email,
        NEW.raw_user_meta_data->>'full_name',
        NEW.raw_user_meta_data->>'avatar_url',
        CASE WHEN NEW.email = 'ravihbhatt05@gmail.com' THEN 'admin'    ELSE 'user'    END,
        CASE WHEN NEW.email = 'ravihbhatt05@gmail.com' THEN 'approved' ELSE 'pending' END,
        CASE WHEN NEW.email = 'ravihbhatt05@gmail.com' THEN NOW()      ELSE NULL      END
    )
    ON CONFLICT (user_id) DO NOTHING;
    RETURN NEW;
END;
$$;

-- ---------------------------------------------------------------------------
-- 11. Quota: administrators are unmetered.
--     Overrides can_user_scan from schema.sql.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.can_user_scan(p_user_id UUID)
RETURNS BOOLEAN
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_status TEXT;
    v_role   TEXT;
    v_used   INT;
    v_quota  INT;
    v_reset  DATE;
BEGIN
    SELECT status, role, scans_used_today, scan_quota_per_day, quota_reset_at
    INTO v_status, v_role, v_used, v_quota, v_reset
    FROM public.profiles
    WHERE user_id = p_user_id;

    IF v_status IS NULL OR v_status <> 'approved' THEN
        RETURN FALSE;
    END IF;

    -- Roll the daily counter over before comparing it against the limit.
    IF v_reset < CURRENT_DATE THEN
        UPDATE public.profiles
        SET scans_used_today = 0, quota_reset_at = CURRENT_DATE
        WHERE user_id = p_user_id;
        v_used := 0;
    END IF;

    -- Admins are unmetered. The counter still increments, for reporting only.
    IF v_role = 'admin' THEN
        RETURN TRUE;
    END IF;

    RETURN COALESCE(v_used, 0) < COALESCE(v_quota, 0);
END;
$$;

-- ---------------------------------------------------------------------------
-- 12. Dashboard stats, with an `unlimited` flag so the UI can render
--     "Unlimited" for admins instead of a countdown to zero.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.get_dashboard_stats(p_user_id UUID)
RETURNS JSON
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_stats JSON;
    v_role  TEXT;
    v_quota INT;
    v_used  INT;
BEGIN
    SELECT role, scan_quota_per_day, scans_used_today
    INTO v_role, v_quota, v_used
    FROM public.profiles WHERE user_id = p_user_id;

    SELECT json_build_object(
        'total_scans',       COUNT(*),
        'total_findings',    COALESCE(SUM(findings_count), 0),
        'critical_findings', COALESCE(SUM(critical_count), 0),
        'high_findings',     COALESCE(SUM(high_count), 0),
        'medium_findings',   COALESCE(SUM(medium_count), 0),
        'low_findings',      COALESCE(SUM(low_count), 0),
        'avg_duration_ms',   COALESCE(AVG(duration_ms) FILTER (WHERE status = 'completed'), 0),
        'scans_today',       COUNT(*) FILTER (WHERE created_at::date = CURRENT_DATE),
        'repos_scanned',     COUNT(DISTINCT repository_url),
        'unlimited',         (v_role = 'admin'),
        'quota_remaining',   CASE WHEN v_role = 'admin' THEN NULL
                                  ELSE GREATEST(0, COALESCE(v_quota,0) - COALESCE(v_used,0)) END,
        'quota_total',       CASE WHEN v_role = 'admin' THEN NULL ELSE v_quota END
    ) INTO v_stats
    FROM public.scans
    WHERE user_id = p_user_id;

    RETURN v_stats;
END;
$$;
