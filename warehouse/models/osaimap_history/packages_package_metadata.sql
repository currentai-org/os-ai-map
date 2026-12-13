-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.osaimap_history.packages_package_metadata
--
-- History of currentai.signal_packages.package_metadata, which holds only its latest sweep.
-- One row per declared package and sweep day, including lifetime Docker pulls; observed_date is
-- the upstream's own sweep date (R-2026-11-28-c), so a second run over the same sweep adds nothing.
SELECT
  product_slug, artifact_kind, package, CAST(fetched_at AS DATE) AS observed_date, fetched_at,
  http_status, latest_version, latest_upload_at, installs_30d, installs_90d, installs_365d,
  pull_count_lifetime
FROM currentai.signal_packages.package_metadata
