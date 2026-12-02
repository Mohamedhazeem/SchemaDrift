-- Fixed approval transition functions (architecture.md §5.6 and §7.3).
-- NOLOGIN, non-BYPASSRLS owner; the API and worker get EXECUTE only.
GRANT schemadrift_approval_transition TO schemadrift_migrator;
GRANT CREATE ON SCHEMA app TO schemadrift_approval_transition;

-- Transition-function owner may update only the state-machine columns written by
-- app.decide_approval, app.claim_approved_action and app.finish_approved_action
-- (architecture.md §5.6). No other table or column is granted.
GRANT UPDATE (
  decision, decided_by, decided_at,
  execution_status, execution_attempts, execution_lease_expires_at,
  execution_started_at, execution_completed_at, last_error_code,
  external_resource_id, external_resource_url, external_result
) ON app.approvals TO schemadrift_approval_transition;

SET ROLE schemadrift_approval_transition;

CREATE FUNCTION app.decide_approval(
  p_approval_id uuid,
  p_action_hash bytea,
  p_decision text
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
DECLARE
  v_tenant_id uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
  v_actor_id uuid := NULLIF(current_setting('app.actor_id', true), '')::uuid;
  v_tier smallint;
  v_requested_by uuid;
BEGIN
  IF v_tenant_id IS NULL OR v_actor_id IS NULL
     OR (p_decision IS DISTINCT FROM 'approved' AND p_decision IS DISTINCT FROM 'rejected') THEN
    RETURN false;
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM app.tenant_memberships AS m
    WHERE m.tenant_id = v_tenant_id
      AND m.user_id = v_actor_id
      AND m.status = 'active'
      AND m.role IN ('owner', 'approver')
  ) THEN
    RETURN false;
  END IF;

  SELECT a.tier, a.requested_by
    INTO v_tier, v_requested_by
  FROM app.approvals AS a
  WHERE a.tenant_id = v_tenant_id
    AND a.id = p_approval_id
    AND a.action_hash = p_action_hash
    AND a.decision = 'pending'
    AND a.expires_at > clock_timestamp();

  IF NOT FOUND THEN
    RETURN false;
  END IF;
  IF v_tier = 3 AND (
      v_requested_by = v_actor_id
      OR current_setting('app.step_up_verified', true) IS DISTINCT FROM 'true'
  ) THEN
    RETURN false;
  END IF;

  UPDATE app.approvals
  SET decision = p_decision,
      decided_by = v_actor_id,
      decided_at = clock_timestamp()
  WHERE tenant_id = v_tenant_id
    AND id = p_approval_id
    AND action_hash = p_action_hash
    AND decision = 'pending'
    AND expires_at > clock_timestamp();
  RETURN FOUND;
END
$function$;

CREATE FUNCTION app.claim_approved_action(
  p_approval_id uuid,
  p_action_hash bytea,
  p_lease_seconds integer
) RETURNS TABLE (
  approval_id uuid,
  action_type text,
  tier smallint,
  action_payload jsonb,
  action_hash bytea,
  idempotency_key text
)
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
DECLARE
  v_tenant_id uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
BEGIN
  IF v_tenant_id IS NULL OR p_lease_seconds IS NULL OR p_lease_seconds NOT BETWEEN 1 AND 300 THEN
    RETURN;
  END IF;

  RETURN QUERY
  UPDATE app.approvals AS a
  SET execution_status = 'in_progress',
      execution_attempts = a.execution_attempts + 1,
      execution_lease_expires_at = clock_timestamp() + make_interval(secs => p_lease_seconds),
      execution_started_at = COALESCE(a.execution_started_at, clock_timestamp())
  WHERE a.tenant_id = v_tenant_id
    AND a.id = p_approval_id
    AND a.action_hash = p_action_hash
    AND a.decision = 'approved'
    AND a.expires_at > clock_timestamp()
    AND a.execution_status = 'not_started'
    AND a.tier = 3
    AND a.action_type = 'github_draft_pr'
  RETURNING a.id, a.action_type, a.tier, a.action_payload, a.action_hash, a.idempotency_key;
END
$function$;

CREATE FUNCTION app.finish_approved_action(
  p_approval_id uuid,
  p_action_hash bytea,
  p_execution_status text,
  p_last_error_code text DEFAULT NULL,
  p_external_resource_id text DEFAULT NULL,
  p_external_resource_url text DEFAULT NULL,
  p_external_result jsonb DEFAULT NULL
) RETURNS boolean
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
DECLARE
  v_tenant_id uuid := NULLIF(current_setting('app.tenant_id', true), '')::uuid;
BEGIN
  IF v_tenant_id IS NULL OR p_execution_status NOT IN ('succeeded', 'uncertain', 'failed')
     OR p_execution_status IS NULL THEN
    RETURN false;
  END IF;
  IF p_external_result IS NOT NULL AND octet_length(p_external_result::text) > 65536 THEN
    RETURN false;
  END IF;

  UPDATE app.approvals
  SET execution_status = p_execution_status,
      execution_lease_expires_at = NULL,
      execution_completed_at = clock_timestamp(),
      last_error_code = p_last_error_code,
      external_resource_id = p_external_resource_id,
      external_resource_url = p_external_resource_url,
      external_result = p_external_result
  WHERE tenant_id = v_tenant_id
    AND id = p_approval_id
    AND action_hash = p_action_hash
    AND decision = 'approved'
    AND execution_status = 'in_progress'
    AND tier = 3
    AND action_type = 'github_draft_pr';
  RETURN FOUND;
END
$function$;

RESET ROLE;
REVOKE CREATE ON SCHEMA app FROM schemadrift_approval_transition;
REVOKE schemadrift_approval_transition FROM schemadrift_migrator;
REVOKE ALL ON FUNCTION app.decide_approval(uuid, bytea, text) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.claim_approved_action(uuid, bytea, integer) FROM PUBLIC;
REVOKE ALL ON FUNCTION app.finish_approved_action(uuid, bytea, text, text, text, text, jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.decide_approval(uuid, bytea, text) TO schemadrift_app;
GRANT EXECUTE ON FUNCTION app.claim_approved_action(uuid, bytea, integer) TO schemadrift_approval_worker;
GRANT EXECUTE ON FUNCTION app.finish_approved_action(uuid, bytea, text, text, text, text, jsonb)
  TO schemadrift_approval_worker;
