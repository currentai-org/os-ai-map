-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.proposals.proposals
-- Input to os-ai-map's proposals bridge (build/proposals.py): one row per proposal, one
-- UNION ALL branch per producer. Kept FULL, never incremental: a producer's rows go when the
-- producer is fixed or disabled. Runs at 10:30 UTC, after its producers and before the
-- bridge's 11:40 UTC read.

-- Producer 1: currentai.int_source_checks.openness_source_checks (daily, 09:00 UTC).
-- A product whose every cited openness source either returned its recorded sha256 (unchanged)
-- or changed while its recorded `shows` still checks out (verified, reverify's shows-match) on
-- the day of the check becomes one redate proposal for that day. A product with any changed,
-- dead, transient or unread source is left out. The bridge reads the last seven days; two weeks are kept.
SELECT
  'redate:' || c.product_slug || ':openness:' || CAST(c.checked_on AS varchar) AS proposal_id,
  CAST('redate' AS varchar)                                                 AS kind,
  c.product_slug                                                            AS product_slug,
  CAST('openness' AS varchar)                                               AS axis,
  c.checked_on                                                              AS observed_at,
  CAST('currentai.int_source_checks.openness_source_checks' AS varchar)     AS producer_model,
  CAST(NULL AS varchar)                                                     AS producer_revision,
  json_format(CAST(array_agg(
    CAST(MAP(ARRAY['url', 'outcome', 'content_sha256'],
             ARRAY[c.source_url, c.outcome, c.content_sha256]) AS JSON)
    ORDER BY c.source_url) AS JSON))                                        AS evidence,
  CAST(max(c.checked_at) AS timestamp)                                      AS created_at
FROM currentai.int_source_checks.openness_source_checks AS c
WHERE c.checked_on >= current_date - INTERVAL '14' DAY
  AND regexp_like(c.product_slug, '^[a-z0-9]+(-[a-z0-9]+)*$')
GROUP BY c.product_slug, c.checked_on
HAVING count(*) > 0
   AND count_if(c.outcome IN ('unchanged', 'verified')) = count(*)
   AND count_if(NOT regexp_like(c.source_url, '^https?://')) = 0
