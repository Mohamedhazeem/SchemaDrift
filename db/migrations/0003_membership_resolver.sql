-- One fixed SECURITY DEFINER membership lookup (architecture.md §5.7).
-- The NOLOGIN BYPASSRLS capability role owns exactly this function and has
-- SELECT on exactly the three identity tables.
GRANT SELECT ON app.tenants, app.users, app.tenant_memberships
  TO schemadrift_membership_resolver;

GRANT schemadrift_membership_resolver TO schemadrift_migrator;
GRANT CREATE ON SCHEMA app TO schemadrift_membership_resolver;
SET ROLE schemadrift_membership_resolver;

CREATE FUNCTION app.resolve_active_membership(
  p_tenant_id uuid,
  p_oidc_issuer text,
  p_oidc_subject text
)
RETURNS TABLE (user_id uuid, tenant_role text)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, app
AS $function$
  SELECT u.id, m.role
  FROM app.users AS u
  JOIN app.tenant_memberships AS m ON m.user_id = u.id
  JOIN app.tenants AS t ON t.id = m.tenant_id
  WHERE m.tenant_id = p_tenant_id
    AND u.oidc_issuer = p_oidc_issuer
    AND u.oidc_subject = p_oidc_subject
    AND m.status = 'active'
    AND t.status = 'active'
$function$;

RESET ROLE;
REVOKE CREATE ON SCHEMA app FROM schemadrift_membership_resolver;
REVOKE schemadrift_membership_resolver FROM schemadrift_migrator;
REVOKE ALL ON FUNCTION app.resolve_active_membership(uuid, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.resolve_active_membership(uuid, text, text)
  TO schemadrift_app;
