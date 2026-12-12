-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.
-- currentai.discovery.discovery_feed

-- Gap Map discovery mart: one row per artifact (repo, model or paper) per as_of_date.
-- Full rebuild over the layer 1 raw tables (raw_*), which hold all history, so a rebuild never
-- loses data. Velocity (star, like, download and upvote deltas) comes from that history. If a
-- raw table has no rows for a day, that source contributes nothing that day and the rest builds.
WITH
-- Data rows only: each raw table also holds one status row per run (fetch_status set),
-- which source_health reads and which must not reach the feed.
gh_rows AS (SELECT * FROM currentai.discovery.raw_github_search WHERE fetch_status IS NULL),
hfm_rows AS (SELECT * FROM currentai.discovery.raw_hf_models WHERE fetch_status IS NULL),
hfd_rows AS (SELECT * FROM currentai.discovery.raw_hf_daily_papers WHERE fetch_status IS NULL),
arxiv_rows AS (SELECT * FROM currentai.discovery.raw_arxiv WHERE fetch_status IS NULL),
hn_rows AS (SELECT * FROM currentai.discovery.raw_hn_stories WHERE fetch_status IS NULL),
reddit_rows AS (SELECT * FROM currentai.discovery.raw_reddit_mentions WHERE fetch_status IS NULL),
linked_rows AS (SELECT * FROM currentai.discovery.raw_linked_artifact_stats WHERE fetch_status IS NULL),
ai_keywords AS (
  -- Edit this list to change what counts as AI/ML. Matched case-insensitively on word
  -- boundaries against a repo's name and description. The AI-relevance gate below uses it.
  SELECT concat(
    '\b(',
    array_join(ARRAY[
      'ai', 'a\.i\.', 'artificial intelligence', 'machine learning', 'ml', 'deep learning',
      'neural', 'neural networks?', 'llms?', 'large language models?', 'language models?', 'slms?',
      'gpt\d*', 'chatgpt', 'openai', 'anthropic', 'claude', 'gemini', 'llama\d*', 'mistral', 'qwen\d*',
      'deepseek', 'copilot', 'genai', 'generative', 'agents?', 'agentic', 'mcp', 'rag',
      'retrieval[- ]augmented', 'embeddings?', 'vector (?:database|db|search|store)s?',
      'fine[- ]?tun(?:e|ed|es|ing)', 'inference', 'transformers?', 'diffusion', 'stable diffusion',
      'pytorch', 'tensorflow', 'jax', 'onnx', 'hugging ?face', 'nlp', 'computer vision',
      'reinforcement learning', 'prompts?', 'prompting', 'chatbots?', 'speech recognition',
      'text[- ]to[- ](?:speech|image|video)', 'tts', 'whisper', 'ocr'
    ], '|'),
    ')\b'
  ) AS pattern
),
-- Layer 1 history, reshaped. A raw table with no rows for a day simply contributes nothing
-- to that day; every other source still builds.
repo_snap AS (
  -- Repo stars per day: GitHub search results, plus linked-artifact lookups for repos that
  -- search did not return that day.
  SELECT
    g.as_of_date, g.repo_key, g.repo, g.url, g.description, g.created_at, g.stars,
    g.license_spdx, g.language, g.is_archived, true AS found_by_search
  FROM gh_rows g
  UNION ALL
  SELECT
    l.as_of_date, l.artifact_key, l.artifact_id, l.url, l.description, l.created_at, l.stars,
    l.license, l.language, coalesce(l.is_archived, false), false
  FROM linked_rows l
  WHERE l.artifact_type = 'repo'
    AND NOT EXISTS (
      SELECT 1 FROM gh_rows g2
      WHERE g2.as_of_date = l.as_of_date AND g2.repo_key = l.artifact_key
    )
),
model_snap AS (
  -- Model likes and downloads per day: the HF new and trending lists, plus linked-artifact
  -- lookups for models not on those lists that day. A new model counts as found only with at
  -- least 1 like or 50 downloads (brand-new repos are mostly empty uploads).
  SELECT
    m.as_of_date, m.model_id, m.created_at, m.downloads_30d, m.likes, m.trending_score,
    m.pipeline_tag, m.license, m.arxiv_id,
    m.found_new AND (m.likes >= 1 OR m.downloads_30d >= 50) AS found_new,
    m.found_trending
  FROM hfm_rows m
  UNION ALL
  SELECT
    l.as_of_date, l.artifact_id, l.created_at, l.downloads_30d, l.likes, CAST(NULL AS double),
    l.pipeline_tag, l.license, l.arxiv_id, false, false
  FROM linked_rows l
  WHERE l.artifact_type = 'model'
    AND NOT EXISTS (
      SELECT 1 FROM hfm_rows m2
      WHERE m2.as_of_date = l.as_of_date AND lower(m2.model_id) = l.artifact_key
    )
),
paper_hist AS (
  -- HF Daily Papers and arXiv merged by paper per day. HF Daily supplies title, summary and
  -- upvotes; arXiv fills the category, a missing title or repo, and the linked HF model.
  -- Papers linked from Hacker News that neither source returned that day come from the
  -- linked-artifact lookups.
  SELECT
    coalesce(d.as_of_date, a.as_of_date) AS as_of_date,
    coalesce(d.arxiv_id, a.arxiv_id) AS arxiv_id,
    coalesce(d.title, a.title) AS title,
    coalesce(d.summary, a.summary) AS summary,
    coalesce(d.published_at, a.published_at) AS published_at,
    a.primary_category,
    d.upvotes AS hf_upvotes,
    d.github_stars AS hf_github_stars,
    coalesce(d.github_repo, a.github_repo) AS github_repo,
    a.hf_model,
    d.arxiv_id IS NOT NULL AS found_hf_daily,
    coalesce(a.in_window, false) AS found_arxiv
  FROM hfd_rows d
  FULL OUTER JOIN arxiv_rows a
    ON a.as_of_date = d.as_of_date AND a.arxiv_id = d.arxiv_id
  UNION ALL
  SELECT
    l.as_of_date, l.artifact_id, l.title, l.summary, l.published_at, l.primary_category,
    CAST(NULL AS bigint), CAST(NULL AS bigint), l.github_repo, l.hf_model, false, false
  FROM linked_rows l
  WHERE l.artifact_type = 'paper'
    AND NOT EXISTS (
      SELECT 1 FROM hfd_rows d2
      WHERE d2.as_of_date = l.as_of_date AND d2.arxiv_id = l.artifact_id
    )
    AND NOT EXISTS (
      SELECT 1 FROM arxiv_rows a2
      WHERE a2.as_of_date = l.as_of_date AND a2.arxiv_id = l.artifact_id
    )
),
paper_snap AS (
  -- Every HF Daily row each day (upvotes are tracked over time), HN-linked papers, and
  -- arXiv-only papers only on the first day they appear (the 4-day window repeats them).
  SELECT * FROM (
    SELECT h.*, min(h.as_of_date) OVER (PARTITION BY h.arxiv_id) AS first_as_of_date
    FROM paper_hist h
  )
  WHERE found_hf_daily OR NOT found_arxiv OR as_of_date = first_as_of_date
),
hn_repo AS (
  SELECT s.as_of_date, lower(t.x) AS k, max(s.points) AS hn_points, max(s.num_comments) AS hn_comments,
         bool_or(s.hf_models IS NOT NULL OR s.arxiv_ids IS NOT NULL) AS hn_links_ai
  FROM hn_rows s
  CROSS JOIN UNNEST(split(s.github_repos, ',')) AS t(x)
  WHERE s.github_repos IS NOT NULL
  GROUP BY 1, 2
),
hn_model AS (
  SELECT s.as_of_date, lower(t.x) AS k, max(s.points) AS hn_points, max(s.num_comments) AS hn_comments
  FROM hn_rows s
  CROSS JOIN UNNEST(split(s.hf_models, ',')) AS t(x)
  WHERE s.hf_models IS NOT NULL
  GROUP BY 1, 2
),
hn_paper AS (
  SELECT s.as_of_date, t.x AS k, max(s.points) AS hn_points, max(s.num_comments) AS hn_comments
  FROM hn_rows s
  CROSS JOIN UNNEST(split(s.arxiv_ids, ',')) AS t(x)
  WHERE s.arxiv_ids IS NOT NULL
  GROUP BY 1, 2
),
repo_base AS (
  SELECT
    s.as_of_date,
    s.repo_key,
    s.repo AS artifact_id,
    s.url,
    s.repo AS name,
    s.description,
    CAST(s.created_at AS timestamp(6)) AS created_at,
    s.stars,
    s.license_spdx AS license,
    s.language AS category,
    s.stars - p1.stars AS stars_gained_1d,
    s.stars - p7.stars AS stars_gained_7d,
    s.found_by_search,
    rm.repo_key IS NOT NULL AS in_reddit,
    h.k IS NOT NULL AS in_hn,
    h.hn_points,
    h.hn_comments,
    regexp_like(lower(s.repo || ' ' || coalesce(s.description, '')), (SELECT pattern FROM ai_keywords)) AS keyword_match,
    coalesce(h.hn_links_ai, false) AS hn_links_ai
  FROM repo_snap s
  LEFT JOIN repo_snap p1
    ON p1.repo_key = s.repo_key AND p1.as_of_date = date_add('day', -1, s.as_of_date)
  LEFT JOIN repo_snap p7
    ON p7.repo_key = s.repo_key AND p7.as_of_date = date_add('day', -7, s.as_of_date)
  LEFT JOIN reddit_rows rm
    ON rm.repo_key = s.repo_key AND rm.as_of_date = s.as_of_date
  LEFT JOIN hn_repo h ON h.k = s.repo_key AND h.as_of_date = s.as_of_date
  WHERE NOT s.is_archived
),
repos AS (
  SELECT
    b.as_of_date,
    'repo' AS entity_type,
    b.artifact_id,
    b.url,
    b.name,
    b.description,
    b.created_at,
    filter(
      ARRAY[
        CASE WHEN b.found_by_search THEN 'github_search' END,
        CASE WHEN b.in_reddit THEN 'reddit' END,
        CASE WHEN b.in_hn THEN 'hackernews' END,
        CASE WHEN b.stars_gained_1d >= 10 THEN 'star_snapshots' END
      ],
      x -> x IS NOT NULL
    ) AS discovery_sources,
    CAST(b.stars AS bigint) AS stars,
    CAST(NULL AS bigint) AS downloads_30d,
    CAST(NULL AS bigint) AS likes,
    CAST(NULL AS bigint) AS upvotes,
    CAST(NULL AS bigint) AS citations,
    CAST(b.hn_points AS bigint) AS hn_points,
    CAST(b.hn_comments AS bigint) AS hn_comments,
    CAST(b.stars_gained_1d AS bigint) AS stars_gained_1d,
    CAST(b.stars_gained_7d AS bigint) AS stars_gained_7d,
    CAST(NULL AS bigint) AS likes_gained_1d,
    CAST(NULL AS bigint) AS downloads_delta_1d,
    CAST(NULL AS double) AS trending_score,
    CASE
      WHEN b.stars_gained_1d IS NOT NULL THEN CAST(b.stars_gained_1d AS double)
      WHEN b.created_at >= date_add('day', -7, CAST(b.as_of_date AS timestamp(6)))
        THEN CAST(b.stars AS double) / greatest(date_diff('day', b.created_at, CAST(b.as_of_date AS timestamp(6))), 1)
    END AS growth_signal,
    CASE
      WHEN b.stars_gained_1d IS NOT NULL THEN 'stars_gained_1d'
      WHEN b.created_at >= date_add('day', -7, CAST(b.as_of_date AS timestamp(6))) THEN 'stars_per_day_of_age'
    END AS growth_signal_basis,
    b.license,
    b.category,
    CAST(b.stars AS double) AS primary_signal,
    CAST(NULL AS varchar) AS linked_repo,
    CAST(NULL AS varchar) AS linked_model,
    (
      SELECT max_by(p.arxiv_id, coalesce(p.hf_upvotes, 0))
      FROM paper_snap p
      WHERE p.as_of_date = b.as_of_date AND lower(p.github_repo) = b.repo_key
    ) AS linked_paper,
    (
      b.keyword_match
      OR b.hn_links_ai
      OR EXISTS (
        SELECT 1 FROM paper_snap p2
        WHERE p2.as_of_date = b.as_of_date AND lower(p2.github_repo) = b.repo_key
      )
    ) AS ai_relevant,
    CAST(NULL AS bigint) AS upvotes_gained_1d
  FROM repo_base b
  WHERE b.found_by_search
     OR b.in_reddit
     OR b.in_hn
     OR b.stars_gained_1d >= 10
),
models AS (
  SELECT
    s.as_of_date,
    'model' AS entity_type,
    s.model_id AS artifact_id,
    'https://huggingface.co/' || s.model_id AS url,
    s.model_id AS name,
    CAST(NULL AS varchar) AS description,
    CAST(s.created_at AS timestamp(6)) AS created_at,
    filter(
      ARRAY[
        CASE WHEN s.found_new THEN 'hf_new' END,
        CASE WHEN s.found_trending THEN 'hf_trending' END,
        CASE WHEN h.k IS NOT NULL THEN 'hackernews' END
      ],
      x -> x IS NOT NULL
    ) AS discovery_sources,
    CAST(NULL AS bigint) AS stars,
    CAST(s.downloads_30d AS bigint) AS downloads_30d,
    CAST(s.likes AS bigint) AS likes,
    CAST(NULL AS bigint) AS upvotes,
    CAST(NULL AS bigint) AS citations,
    CAST(h.hn_points AS bigint) AS hn_points,
    CAST(h.hn_comments AS bigint) AS hn_comments,
    CAST(NULL AS bigint) AS stars_gained_1d,
    CAST(NULL AS bigint) AS stars_gained_7d,
    CAST(s.likes - p1.likes AS bigint) AS likes_gained_1d,
    CAST(s.downloads_30d - p1.downloads_30d AS bigint) AS downloads_delta_1d,
    s.trending_score,
    s.trending_score AS growth_signal,
    CASE WHEN s.trending_score IS NOT NULL THEN 'hf_trending_score' END AS growth_signal_basis,
    s.license AS license,
    s.pipeline_tag AS category,
    CAST(s.downloads_30d AS double) AS primary_signal,
    (
      SELECT max(p.github_repo)
      FROM paper_snap p
      WHERE p.as_of_date = s.as_of_date AND p.arxiv_id = s.arxiv_id
    ) AS linked_repo,
    CAST(NULL AS varchar) AS linked_model,
    s.arxiv_id AS linked_paper,
    true AS ai_relevant,
    CAST(NULL AS bigint) AS upvotes_gained_1d
  FROM model_snap s
  LEFT JOIN model_snap p1
    ON p1.model_id = s.model_id AND p1.as_of_date = date_add('day', -1, s.as_of_date)
  LEFT JOIN hn_model h ON h.k = lower(s.model_id) AND h.as_of_date = s.as_of_date
  WHERE s.found_new OR s.found_trending OR h.k IS NOT NULL
),
papers AS (
  SELECT
    s.as_of_date,
    'paper' AS entity_type,
    s.arxiv_id AS artifact_id,
    'https://arxiv.org/abs/' || s.arxiv_id AS url,
    s.title AS name,
    s.summary AS description,
    CAST(s.published_at AS timestamp(6)) AS created_at,
    filter(
      ARRAY[
        CASE WHEN s.found_hf_daily THEN 'hf_daily_papers' END,
        CASE WHEN s.found_arxiv THEN 'arxiv' END,
        CASE WHEN h.k IS NOT NULL THEN 'hackernews' END
      ],
      x -> x IS NOT NULL
    ) AS discovery_sources,
    CAST(s.hf_github_stars AS bigint) AS stars,
    CAST(NULL AS bigint) AS downloads_30d,
    CAST(NULL AS bigint) AS likes,
    CAST(s.hf_upvotes AS bigint) AS upvotes,
    CAST(NULL AS bigint) AS citations,
    CAST(h.hn_points AS bigint) AS hn_points,
    CAST(h.hn_comments AS bigint) AS hn_comments,
    CAST(NULL AS bigint) AS stars_gained_1d,
    CAST(NULL AS bigint) AS stars_gained_7d,
    CAST(NULL AS bigint) AS likes_gained_1d,
    CAST(NULL AS bigint) AS downloads_delta_1d,
    CAST(NULL AS double) AS trending_score,
    CAST(s.hf_upvotes AS double) AS growth_signal,
    CASE WHEN s.hf_upvotes IS NOT NULL THEN 'hf_upvotes' END AS growth_signal_basis,
    CAST(NULL AS varchar) AS license,
    s.primary_category AS category,
    CAST(coalesce(s.hf_upvotes, 0) AS double) AS primary_signal,
    s.github_repo AS linked_repo,
    coalesce(
      s.hf_model,
      (
        SELECT max_by(m.model_id, m.downloads_30d)
        FROM model_snap m
        WHERE m.as_of_date = s.as_of_date AND m.arxiv_id = s.arxiv_id
      )
    ) AS linked_model,
    CAST(NULL AS varchar) AS linked_paper,
    true AS ai_relevant,
    CAST(s.hf_upvotes - p1.hf_upvotes AS bigint) AS upvotes_gained_1d
  FROM paper_snap s
  LEFT JOIN paper_hist p1
    ON p1.arxiv_id = s.arxiv_id AND p1.as_of_date = date_add('day', -1, s.as_of_date)
  LEFT JOIN hn_paper h ON h.k = s.arxiv_id AND h.as_of_date = s.as_of_date
),
unioned AS (
  SELECT * FROM repos
  UNION ALL SELECT * FROM models
  UNION ALL SELECT * FROM papers
),
flagged AS (
  SELECT
    u.*,
    min(u.as_of_date) OVER (PARTITION BY u.entity_type, u.artifact_id) AS first_seen_at,
    element_at(first_value(u.discovery_sources) OVER (
      PARTITION BY u.entity_type, u.artifact_id ORDER BY u.as_of_date
    ), 1) AS first_discovery_source,
    u.created_at >= date_add('day', -7, CAST(u.as_of_date AS timestamp(6))) AS is_new
  FROM unioned u
),
gated AS (
  -- AI-relevance gate, applied before ranking. Only repos whose first discovery source is
  -- Hacker News are gated: github_search is already filtered by AI topics and keywords upstream,
  -- and models and papers pass through unchanged.
  SELECT * FROM flagged
  WHERE NOT (entity_type = 'repo' AND first_discovery_source = 'hackernews' AND NOT ai_relevant)
)
SELECT
  as_of_date,
  entity_type,
  artifact_id,
  url,
  name,
  description,
  created_at,
  first_seen_at,
  discovery_sources,
  first_discovery_source,
  stars,
  downloads_30d,
  likes,
  upvotes,
  citations,
  hn_points,
  hn_comments,
  stars_gained_1d,
  stars_gained_7d,
  likes_gained_1d,
  downloads_delta_1d,
  trending_score,
  growth_signal,
  growth_signal_basis,
  license,
  category,
  is_new,
  linked_repo,
  linked_model,
  linked_paper,
  CASE WHEN is_new THEN row_number() OVER (
    PARTITION BY as_of_date, entity_type, is_new
    ORDER BY created_at DESC, primary_signal DESC NULLS LAST, artifact_id
  ) END AS rank_new,
  CASE WHEN growth_signal IS NOT NULL THEN row_number() OVER (
    PARTITION BY as_of_date, entity_type, (growth_signal IS NOT NULL)
    ORDER BY growth_signal DESC, primary_signal DESC NULLS LAST, artifact_id
  ) END AS rank_growth,
  CAST(NULL AS array(varchar)) AS tags,
  upvotes_gained_1d
FROM gated
