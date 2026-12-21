-- Database fingerprint for backup/restore checks (P3-5 restore rehearsal; reused by P3-6/P3-7).
-- Prints the schema version, the row count of every table and materialized view, the money in the
-- fact tables, and the recorded graph projection version (the latest successful `v2_graph` run in
-- dataset_partition). A restored copy is good when its fingerprint equals the source's line for
-- line: `make db-fingerprint` on both and diff (docs/infrastructure/local_dev.md, "Backup and restore").
-- Generic on purpose: tables are listed from the catalog, so it keeps working after P3-7 drops the
-- legacy tables.
\pset footer off
\pset tuples_only on
\pset format unaligned
\pset fieldsep '\t'

SELECT 'alembic_version', version_num FROM alembic_version;

SELECT 'rows', c.relname,
       (xpath('/row/n/text()', query_to_xml(format('SELECT count(*) AS n FROM %I.%I', n.nspname, c.relname),
                                            false, true, '')))[1]::text::bigint
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public' AND c.relkind IN ('r', 'm', 'p')
ORDER BY c.relname;

SELECT 'money', t.name, t.brl
FROM (
    SELECT 'amendment_payment.value_brl' AS name,
           (SELECT coalesce(sum(value_brl), 0) FROM amendment_payment)::text AS brl
    UNION ALL SELECT 'quota_expense.net_brl', (SELECT coalesce(sum(net_brl), 0) FROM quota_expense)::text
    UNION ALL SELECT 'supplier_totals.total_brl', (SELECT coalesce(sum(total_brl), 0) FROM supplier_totals)::text
) t
ORDER BY t.name;

SELECT 'partitions_ok', source, count(*) FILTER (WHERE status = 'ok'), count(*) FILTER (WHERE status = 'error')
FROM dataset_partition GROUP BY source ORDER BY source;

SELECT 'graph_projection_version', id, profile, persisted_rows, persisted_sum_brl, loaded_at
FROM dataset_partition
WHERE source = 'v2_graph' AND partition_key = 'projection' AND status = 'ok'
ORDER BY loaded_at DESC, id DESC
LIMIT 1;
