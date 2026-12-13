-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.osaimap_history.huggingface_artifact_state
--
-- History of currentai.signal_huggingface.artifact_state, which holds only its latest sweep.
-- One row per declared Hugging Face artifact and sweep day; observed_date is the upstream's own
-- sweep date (R-2026-11-28-c), so a second run over the same sweep adds nothing.
SELECT
  product_slug, artifact_kind, artifact_id, CAST(fetched_at AS DATE) AS observed_date, fetched_at,
  http_status, downloads_30d, likes, license, is_gated, is_private, is_disabled, last_modified
FROM currentai.signal_huggingface.artifact_state
