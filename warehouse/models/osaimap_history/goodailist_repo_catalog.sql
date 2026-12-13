-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.osaimap_history.goodailist_repo_catalog
--
-- History of currentai.signal_goodailist.repo_catalog, which holds only its latest catalog.
-- One row per listed repository and catalog day: the candidate pool's memory. observed_date is the
-- catalog's own update date (R-2026-11-28-c), so a week the site did not update adds nothing.
SELECT
  repo, CAST(source_updated_at AS DATE) AS observed_date, source_updated_at, category, subcat,
  language, stars, forks, contributors, star_7d, created_at, first_seen, archived
FROM currentai.signal_goodailist.repo_catalog
