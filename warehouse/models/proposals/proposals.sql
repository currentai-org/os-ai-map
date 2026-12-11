-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.proposals.proposals
-- Input to os-ai-map's proposals bridge (build/proposals.py): one row per proposal, one
-- UNION ALL branch per producer. Kept FULL, never incremental: a producer's rows go when the
-- producer is fixed or disabled. Runs at 10:30 UTC, after its producers and before the
-- bridge's 11:40 UTC read. Columns a kind does not use are NULL in its branch: product_slug and
-- axis belong to redate, category_slug and artifacts to new-candidate.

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
  CAST(max(c.checked_at) AS timestamp)                                      AS created_at,
  CAST(NULL AS varchar)                                                     AS category_slug,
  CAST(NULL AS varchar)                                                     AS artifacts
FROM currentai.int_source_checks.openness_source_checks AS c
WHERE c.checked_on >= current_date - INTERVAL '14' DAY
  AND regexp_like(c.product_slug, '^[a-z0-9]+(-[a-z0-9]+)*$')
GROUP BY c.product_slug, c.checked_on
HAVING count(*) > 0
   AND count_if(c.outcome IN ('unchanged', 'verified')) = count(*)
   AND count_if(NOT regexp_like(c.source_url, '^https?://')) = 0

UNION ALL

-- Producer 2: currentai.int_candidates.new_candidates (daily, 07:30 UTC).
-- A repository or Hugging Face model the discovery feed saw for the first time, with a stated
-- license, that the map does not hold, and for which the platform LLM suggested a category
-- (ruling R-2026-11-21-c) becomes one new-candidate proposal. The producer writes the id, the
-- artifacts and the evidence; parked candidates (no category, a variant, a format conversion)
-- stay in its table and are not proposed. The applier resolves every artifact again.
SELECT
  n.proposal_id                                                             AS proposal_id,
  CAST('new-candidate' AS varchar)                                          AS kind,
  CAST(NULL AS varchar)                                                     AS product_slug,
  CAST(NULL AS varchar)                                                     AS axis,
  n.observed_on                                                             AS observed_at,
  CAST('currentai.int_candidates.new_candidates' AS varchar)                AS producer_model,
  CAST(NULL AS varchar)                                                     AS producer_revision,
  n.evidence_json                                                           AS evidence,
  CAST(n.selected_at AS timestamp)                                          AS created_at,
  n.category_slug                                                           AS category_slug,
  n.artifacts_json                                                          AS artifacts
FROM currentai.int_candidates.new_candidates AS n
WHERE n.observed_on >= current_date - INTERVAL '14' DAY
  AND n.outcome = 'proposed'
  AND n.proposal_id IS NOT NULL
  AND length(n.proposal_id) <= 200
  AND regexp_like(n.category_slug, '^[a-z0-9_]+$')
  AND n.artifacts_json IS NOT NULL
  AND n.evidence_json IS NOT NULL
