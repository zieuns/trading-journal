-- Single-owner trading journal. Back up records first.
-- In Supabase Authentication > Users, create your own user and copy its UUID.
-- Replace the zero UUID below with that user's UUID. Do not commit your UUID.
-- All changes are transactional. Existing positions are NOT deleted or edited.
BEGIN;
DO $security$
DECLARE
    owner_id uuid := '00000000-0000-0000-0000-000000000000';
    policy_row record;
BEGIN
    IF owner_id = '00000000-0000-0000-0000-000000000000'::uuid
       OR NOT EXISTS (SELECT 1 FROM auth.users WHERE id = owner_id) THEN
        RAISE EXCEPTION 'Replace the placeholder with your own existing Auth user UUID.';
    END IF;

    EXECUTE 'ALTER TABLE public.positions ENABLE ROW LEVEL SECURITY';
    EXECUTE 'REVOKE ALL ON TABLE public.positions FROM PUBLIC, anon, authenticated';
    EXECUTE 'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.positions TO authenticated';

    -- Supabase permissive policies are OR-combined. Remove old ones first.
    FOR policy_row IN SELECT policyname FROM pg_policies
        WHERE schemaname = 'public' AND tablename = 'positions'
    LOOP
        EXECUTE format('DROP POLICY %I ON public.positions', policy_row.policyname);
    END LOOP;

    EXECUTE format(
        'CREATE POLICY "Only journal owner" ON public.positions FOR ALL TO authenticated USING ((SELECT auth.uid()) = %L::uuid) WITH CHECK ((SELECT auth.uid()) = %L::uuid)',
        owner_id, owner_id
    );
END;
$security$;
COMMIT;

-- Verify that RLS is enabled and only the owner policy remains.
SELECT relrowsecurity AS rls_enabled
FROM pg_class WHERE oid = 'public.positions'::regclass;
SELECT policyname, roles, cmd, qual, with_check
FROM pg_policies WHERE schemaname = 'public' AND tablename = 'positions';
SELECT has_table_privilege('anon', 'public.positions', 'SELECT') AS anonymous_read,
       has_table_privilege('anon', 'public.positions', 'INSERT') AS anonymous_insert,
       has_table_privilege('anon', 'public.positions', 'UPDATE') AS anonymous_update,
       has_table_privilege('anon', 'public.positions', 'DELETE') AS anonymous_delete;
