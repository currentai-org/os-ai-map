-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.
-- currentai.discovery.linked_artifact_candidates

-- Artifacts linked from Hacker News, Reddit or papers in the last 7 days that the day's source
-- lists did not return, so raw_linked_artifact_stats knows what to look up. Repos missing from
-- raw_github_search, models missing from raw_hf_models, and papers missing from raw_arxiv and
-- raw_hf_daily_papers, all for yesterday (as_of_date = current_date - 1). One row per artifact.
-- Derived from layer 1 only, so it is a FULL rebuild with no history of its own.
WITH
-- Data rows only: each raw table also holds one status row per run (fetch_status set),
-- which source_health reads and which must not reach the feed.
gh_rows AS (SELECT * FROM currentai.discovery.raw_github_search WHERE fetch_status IS NULL),
hfm_rows AS (SELECT * FROM currentai.discovery.raw_hf_models WHERE fetch_status IS NULL),
hfd_rows AS (SELECT * FROM currentai.discovery.raw_hf_daily_papers WHERE fetch_status IS NULL),
arxiv_rows AS (SELECT * FROM currentai.discovery.raw_arxiv WHERE fetch_status IS NULL),
hn_rows AS (SELECT * FROM currentai.discovery.raw_hn_stories WHERE fetch_status IS NULL),
reddit_rows AS (SELECT * FROM currentai.discovery.raw_reddit_mentions WHERE fetch_status IS NULL),
links AS (
  SELECT 'repo' AS artifact_type, trim(t.x) AS artifact_id, 'hackernews' AS source
  FROM hn_rows s
  CROSS JOIN UNNEST(split(s.github_repos, ',')) AS t(x)
  WHERE s.as_of_date >= date_add('day', -7, current_date) AND s.github_repos IS NOT NULL
  UNION ALL
  SELECT 'model', trim(t.x), 'hackernews'
  FROM hn_rows s
  CROSS JOIN UNNEST(split(s.hf_models, ',')) AS t(x)
  WHERE s.as_of_date >= date_add('day', -7, current_date) AND s.hf_models IS NOT NULL
  UNION ALL
  SELECT 'paper', trim(t.x), 'hackernews'
  FROM hn_rows s
  CROSS JOIN UNNEST(split(s.arxiv_ids, ',')) AS t(x)
  WHERE s.as_of_date >= date_add('day', -7, current_date) AND s.arxiv_ids IS NOT NULL
  UNION ALL
  SELECT 'repo', r.repo, 'reddit'
  FROM reddit_rows r
  WHERE r.as_of_date >= date_add('day', -7, current_date)
  UNION ALL
  SELECT 'repo', d.github_repo, 'hf_daily_papers'
  FROM hfd_rows d
  WHERE d.as_of_date >= date_add('day', -7, current_date) AND d.github_repo IS NOT NULL
  UNION ALL
  SELECT 'repo', a.github_repo, 'arxiv'
  FROM arxiv_rows a
  WHERE a.as_of_date >= date_add('day', -7, current_date) AND a.github_repo IS NOT NULL
  UNION ALL
  SELECT 'model', a.hf_model, 'arxiv'
  FROM arxiv_rows a
  WHERE a.as_of_date >= date_add('day', -7, current_date) AND a.hf_model IS NOT NULL
),
valid AS (
  SELECT artifact_type, artifact_id, lower(artifact_id) AS artifact_key, source
  FROM links
  WHERE (artifact_type IN ('repo', 'model') AND regexp_like(artifact_id, '^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$'))
     OR (artifact_type = 'paper' AND regexp_like(artifact_id, '^\d{4}\.\d{4,5}$'))
)
SELECT
  v.artifact_type,
  v.artifact_key,
  min(v.artifact_id) AS artifact_id,
  array_join(array_sort(array_distinct(array_agg(v.source))), ',') AS linked_from
FROM valid v
WHERE NOT (v.artifact_type = 'repo' AND EXISTS (
    SELECT 1 FROM gh_rows g
    WHERE g.as_of_date = date_add('day', -1, current_date) AND g.repo_key = v.artifact_key))
  AND NOT (v.artifact_type = 'model' AND EXISTS (
    SELECT 1 FROM hfm_rows m
    WHERE m.as_of_date = date_add('day', -1, current_date) AND lower(m.model_id) = v.artifact_key))
  AND NOT (v.artifact_type = 'paper' AND EXISTS (
    SELECT 1 FROM arxiv_rows a
    WHERE a.as_of_date = date_add('day', -1, current_date) AND a.arxiv_id = v.artifact_key))
  AND NOT (v.artifact_type = 'paper' AND EXISTS (
    SELECT 1 FROM hfd_rows d
    WHERE d.as_of_date = date_add('day', -1, current_date) AND d.arxiv_id = v.artifact_key))
GROUP BY 1, 2
