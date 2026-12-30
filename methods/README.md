# Methods

How the map scores, one folder per scoring method, and which discovered artifacts it lists. The
facts that a method scores are in `data/` and the scores in `sources/scores/`.

`gap_map_v1/` is the current method.

- `rubrics/` holds the openness ladders that categories share, with the adoption bands for each
  product type. A category uses one through `scoring_recipe: {extends: <name>}`, and keeps its own
  rules in its file under `data/categories/`. [`build/rubrics.py`](../build/rubrics.py) reads them.

`discovery/` is not a scoring method. Its `usage_limits.yaml` says which discovered artifacts are
public before anyone has reviewed them. `topic_check.yaml` says which of the repos among them count
as being about AI.

`automation.yaml` says which kinds of decision may publish without a person, and how to stop them all.

The rubrics were in `sources/rubrics/` until December 29, 2026. Notes in the rubrics and category files,
and dated documents, still name that folder.
