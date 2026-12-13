-- ────── PLATFORM MIRROR (read-only) ──────
-- A snapshot of a model that runs on the OSO platform to build one of the gap map's
-- tables. The platform is the source of truth; nothing deploys from this copy, and
-- editing it here changes nothing. See README.md and manifest.yaml in this folder.

-- currentai.osaimap_history.hfhub_model_universe
--
-- History of currentai.signal_hfhub.model_universe, which holds only its latest sweep.
-- One row per Hugging Face model in the swept universe and sweep day; observed_date is the
-- upstream's own sweep date (R-2026-11-28-c), so a second run over the same sweep adds nothing.
SELECT
  hf_id,
  CAST(fetched_at AS DATE) AS observed_date,
  fetched_at,
  downloads_30d,
  likes,
  license,
  pipeline_tag,
  gated,
  created_at
FROM currentai.signal_hfhub.model_universe
