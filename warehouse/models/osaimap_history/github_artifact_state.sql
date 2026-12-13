-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.osaimap_history.github_artifact_state
--
-- History of currentai.signal_github.artifact_state, which holds only its latest sweep.
-- One row per product repository and sweep day; observed_date is the upstream's own sweep date
-- (R-2026-11-28-c), so a second run over the same sweep adds nothing.
SELECT
  product_slug, repo, CAST(fetched_at AS DATE) AS observed_date, fetched_at, http_status,
  stargazers_count, forks_count, is_archived, license_spdx_id, license_key,
  latest_release_tag, latest_release_published_at, release_count,
  release_asset_downloads, eligible_asset_downloads, eligible_asset_count
FROM currentai.signal_github.artifact_state
