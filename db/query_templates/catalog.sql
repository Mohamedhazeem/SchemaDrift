-- SchemaDrift fixed catalog query templates.
-- Read-only pg_catalog metadata only. Values are bound with %s placeholders.

-- name: server_version
SELECT
    current_setting('server_version') AS server_version,
    current_setting('server_version_num') AS server_version_num;

-- name: tables
SELECT
    c.oid AS table_oid,
    n.nspname AS schema_name,
    c.relname AS table_name,
    c.relkind AS relkind,
    c.relowner AS owner_oid,
    c.relrowsecurity AS row_security,
    c.relforcerowsecurity AS force_row_security,
    c.reltuples::bigint AS estimated_rows,
    pg_catalog.pg_size_pretty(pg_catalog.pg_total_relation_size(c.oid)) AS total_size
FROM pg_catalog.pg_class c
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s
  AND c.relkind IN ('r', 'p', 'v', 'm', 'f')
ORDER BY n.nspname, c.relname;

-- name: columns
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,
    a.attname AS column_name,
    a.attnum AS column_number,
    pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
    a.attnotnull AS not_null,
    a.attidentity AS identity_kind,
    pg_catalog.pg_get_expr(d.adbin, d.adrelid) AS default_expr,
    a.attgenerated AS generated_kind
FROM pg_catalog.pg_attribute a
JOIN pg_catalog.pg_class c ON c.oid = a.attrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_catalog.pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
WHERE n.nspname = %s
  AND c.relname = %s
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY a.attnum;

-- name: indexes
SELECT
    n.nspname AS schema_name,
    t.relname AS table_name,
    i.relname AS index_name,
    i.oid AS index_oid,
    pg_catalog.pg_get_indexdef(i.oid) AS index_definition,
    am.amname AS access_method,
    x.indisunique AS is_unique,
    x.indisprimary AS is_primary,
    x.indisvalid AS is_valid,
    pg_catalog.pg_relation_size(i.oid) AS index_size_bytes
FROM pg_catalog.pg_index x
JOIN pg_catalog.pg_class i ON i.oid = x.indexrelid
JOIN pg_catalog.pg_class t ON t.oid = x.indrelid
JOIN pg_catalog.pg_namespace n ON n.oid = t.relnamespace
JOIN pg_catalog.pg_am am ON am.oid = i.relam
WHERE n.nspname = %s
  AND t.relname = %s
ORDER BY i.relname;

-- name: constraints
SELECT
    n.nspname AS schema_name,
    c.relname AS table_name,
    con.conname AS constraint_name,
    con.contype AS constraint_type,
    pg_catalog.pg_get_constraintdef(con.oid) AS constraint_definition,
    con.convalidated AS is_validated,
    fn.nspname AS foreign_table_schema,
    fc.relname AS foreign_table_name
FROM pg_catalog.pg_constraint con
JOIN pg_catalog.pg_class c ON c.oid = con.conrelid
JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_catalog.pg_class fc ON fc.oid = con.confrelid
LEFT JOIN pg_catalog.pg_namespace fn ON fn.oid = fc.relnamespace
WHERE n.nspname = %s
  AND c.relname = %s
ORDER BY con.contype, con.conname;