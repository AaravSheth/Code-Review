-- ============================================================================
-- CodeSentinel AI - Schema v3 (run AFTER migration-v2.sql)
-- ============================================================================
-- SECURITY FIX — privilege escalation. Apply this immediately.
--
-- migration-v2 created:
--     CREATE POLICY "profiles_update" ON public.profiles
--         FOR UPDATE USING (auth.uid() = user_id OR public.is_admin());
--
-- Postgres row-level security is exactly that: row level. It decides WHICH ROWS
-- a statement may touch, not which columns. So that policy allowed any
-- authenticated user to update every column of their own profile row, including
-- `role`, `status` and `scan_quota_per_day`.
--
-- Because the anon key is public by design (it ships to the browser), any
-- signed-in user could run this from the devtools console and grant themselves
-- administrator access, bypassing the approval gate entirely:
--
--     supabase.from('profiles')
--             .update({ role: 'admin', status: 'approved' })
--             .eq('user_id', myUserId)
--
-- Two independent defences are applied below:
--   1. Column-level privileges  — Postgres refuses the write at the grant layer.
--   2. A BEFORE UPDATE trigger  — refuses it again in case a grant is restored
--                                 later, and covers any role we forgot.
--
-- Legitimate changes still work, because they go through admin_set_user(), which
-- is SECURITY DEFINER and re-checks is_admin().
--
-- Safe to re-run.
-- ============================================================================

-- ---------------------------------------------------------------------------
-- 1. Column-level privileges
-- ---------------------------------------------------------------------------
-- Users keep the ability to edit their own harmless fields (their GitHub token,
-- provider preference, notification flag) but lose the ability to write the
-- columns that grant authority or capacity.

REVOKE UPDATE (
    role,
    status,
    scan_quota_per_day,
    scans_used_today,
    quota_reset_at,
    approved_by,
    approved_at,
    user_id,
    email
) ON public.profiles FROM authenticated;

REVOKE UPDATE ON public.profiles FROM anon;

-- Grant back only what a user may legitimately change about themselves.
GRANT UPDATE (
    full_name,
    avatar_url,
    github_token,
    github_username,
    github_mcp_connected,
    ai_provider,
    notify_on_critical,
    updated_at
) ON public.profiles TO authenticated;

-- ---------------------------------------------------------------------------
-- 2. Trigger guard (defence in depth)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.guard_profile_privileges()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_actor UUID := auth.uid();
    v_changed BOOLEAN;
BEGIN
    v_changed := (NEW.role               IS DISTINCT FROM OLD.role)
              OR (NEW.status             IS DISTINCT FROM OLD.status)
              OR (NEW.scan_quota_per_day IS DISTINCT FROM OLD.scan_quota_per_day)
              OR (NEW.approved_by        IS DISTINCT FROM OLD.approved_by)
              OR (NEW.approved_at        IS DISTINCT FROM OLD.approved_at)
              OR (NEW.user_id            IS DISTINCT FROM OLD.user_id)
              OR (NEW.email              IS DISTINCT FROM OLD.email);

    IF NOT v_changed THEN
        RETURN NEW;
    END IF;

    -- No JWT in scope means a trusted server-side context (service role, or a
    -- SECURITY DEFINER function invoked by the platform). Those are allowed.
    IF v_actor IS NULL THEN
        RETURN NEW;
    END IF;

    -- Otherwise only an administrator may change privilege-bearing columns, and
    -- never on their own row: self-service escalation is the whole attack.
    IF public.is_admin(v_actor) AND v_actor <> OLD.user_id THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION
        'permission denied: role, status and quota are managed by an administrator'
        USING ERRCODE = '42501';
END;
$$;

DROP TRIGGER IF EXISTS profiles_guard_privileges ON public.profiles;
CREATE TRIGGER profiles_guard_privileges
    BEFORE UPDATE ON public.profiles
    FOR EACH ROW EXECUTE FUNCTION public.guard_profile_privileges();

-- ---------------------------------------------------------------------------
-- 3. admin_set_user must bypass the trigger's "not your own row" rule for the
--    quota-only case, and must keep working for status/role changes.
--    It is SECURITY DEFINER, so it sets a flag the trigger honours.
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
    v_actor UUID := auth.uid();
BEGIN
    IF NOT public.is_admin(v_actor) THEN
        RAISE EXCEPTION 'forbidden' USING ERRCODE = '42501';
    END IF;

    -- An admin must not be able to lock themselves out or self-demote, which
    -- would leave the instance with no administrator.
    IF p_target = v_actor AND (
        (p_status IS NOT NULL AND p_status <> 'approved')
        OR (p_role IS NOT NULL AND p_role <> 'admin')
    ) THEN
        RAISE EXCEPTION 'cannot revoke your own access' USING ERRCODE = '42501';
    END IF;

    -- local: reverts automatically at the end of this transaction.
    PERFORM set_config('codesentinel.admin_action', 'on', true);

    UPDATE public.profiles SET
        status             = COALESCE(p_status, status),
        role               = COALESCE(p_role, role),
        scan_quota_per_day = COALESCE(p_quota, scan_quota_per_day),
        approved_at        = CASE WHEN p_status = 'approved' THEN NOW() ELSE approved_at END,
        approved_by        = CASE WHEN p_status = 'approved' THEN v_actor ELSE approved_by END
    WHERE user_id = p_target
    RETURNING * INTO v_row;

    IF v_row.user_id IS NULL THEN
        RAISE EXCEPTION 'user not found';
    END IF;

    INSERT INTO public.audit_logs (user_id, action, resource_type, resource_id, details)
    VALUES (
        v_actor,
        'user.' || COALESCE(p_status, p_role, 'updated'),
        'profile',
        p_target,
        json_build_object('email', v_row.email, 'status', v_row.status, 'role', v_row.role)
    );

    RETURN json_build_object(
        'user_id', v_row.user_id, 'status', v_row.status, 'role', v_row.role,
        'scan_quota_per_day', v_row.scan_quota_per_day
    );
END;
$$;

-- Teach the trigger to accept writes coming from admin_set_user.
CREATE OR REPLACE FUNCTION public.guard_profile_privileges()
RETURNS TRIGGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
DECLARE
    v_actor UUID := auth.uid();
    v_changed BOOLEAN;
BEGIN
    v_changed := (NEW.role               IS DISTINCT FROM OLD.role)
              OR (NEW.status             IS DISTINCT FROM OLD.status)
              OR (NEW.scan_quota_per_day IS DISTINCT FROM OLD.scan_quota_per_day)
              OR (NEW.approved_by        IS DISTINCT FROM OLD.approved_by)
              OR (NEW.approved_at        IS DISTINCT FROM OLD.approved_at)
              OR (NEW.user_id            IS DISTINCT FROM OLD.user_id)
              OR (NEW.email              IS DISTINCT FROM OLD.email);

    IF NOT v_changed THEN
        RETURN NEW;
    END IF;

    -- Written by admin_set_user, which already verified administrator rights.
    IF current_setting('codesentinel.admin_action', true) = 'on' THEN
        RETURN NEW;
    END IF;

    -- Trusted server-side context (service role / platform trigger).
    IF v_actor IS NULL THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION
        'permission denied: role, status and quota are managed by an administrator'
        USING ERRCODE = '42501';
END;
$$;

-- The quota counter is incremented by the app on the user's own row, so it also
-- has to run in a trusted context.
CREATE OR REPLACE FUNCTION public.increment_scan_count(p_user_id UUID)
RETURNS void
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public
AS $$
BEGIN
    PERFORM set_config('codesentinel.admin_action', 'on', true);
    UPDATE public.profiles
    SET scans_used_today = scans_used_today + 1
    WHERE user_id = p_user_id;
END;
$$;

-- can_user_scan resets the daily counter, so it needs the same treatment.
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

    IF v_reset < CURRENT_DATE THEN
        PERFORM set_config('codesentinel.admin_action', 'on', true);
        UPDATE public.profiles
        SET scans_used_today = 0, quota_reset_at = CURRENT_DATE
        WHERE user_id = p_user_id;
        v_used := 0;
    END IF;

    IF v_role = 'admin' THEN
        RETURN TRUE;
    END IF;

    RETURN COALESCE(v_used, 0) < COALESCE(v_quota, 0);
END;
$$;

-- ---------------------------------------------------------------------------
-- 4. Findings: stop a user rewriting a finding's content.
--    Triage should change status only, not let someone edit a critical finding
--    into an informational one to make a report look clean.
-- ---------------------------------------------------------------------------
REVOKE UPDATE ON public.findings FROM authenticated;
GRANT UPDATE (status, resolved_by, resolved_at, resolution_note)
    ON public.findings TO authenticated;

-- ---------------------------------------------------------------------------
-- 5. Scans: a user may cancel or delete their own scan, but must not forge
--    results. Counts and grades are written by the server.
-- ---------------------------------------------------------------------------
REVOKE UPDATE ON public.scans FROM authenticated;
GRANT UPDATE (status, error, completed_at) ON public.scans TO authenticated;

-- ---------------------------------------------------------------------------
-- 6. Verify. Both of these should return no rows if the fix is in place.
-- ---------------------------------------------------------------------------
-- SELECT column_name FROM information_schema.column_privileges
--  WHERE grantee = 'authenticated' AND table_name = 'profiles'
--    AND privilege_type = 'UPDATE'
--    AND column_name IN ('role','status','scan_quota_per_day');
--
-- As a signed-in non-admin, this must now fail with 42501:
--   update profiles set role='admin' where user_id = auth.uid();
-- ============================================================================
