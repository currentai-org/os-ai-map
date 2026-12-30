### View 1 — Map governance (sources → governed outputs)

```mermaid
graph LR
  SRC[sources/]:::src
  subgraph evaluation
    evaluation__adoption_reconciliation[adoption_reconciliation]
    evaluation__axis_facts[axis_facts]
    evaluation__axis_results[axis_results]
    evaluation__axis_rule_matches[axis_rule_matches]
    evaluation__product_adoption_measurements[product_adoption_measurements]
  end
  subgraph observations
    observations__product_adoption_baseline[product_adoption_baseline]
    observations__product_adoption_current[product_adoption_current]
    observations__source_runs[source_runs]
  end
  subgraph registry
    registry__adoption_aggregation_rules[adoption_aggregation_rules]
    registry__adoption_bands[adoption_bands]
    registry__adoption_route_band_sets[adoption_route_band_sets]
    registry__adoption_route_scopes[adoption_route_scopes]
    registry__adoption_routes[adoption_routes]
    registry__artifact_main_products[artifact_main_products]
    registry__axis_assessments[axis_assessments]
    registry__categories[categories]
    registry__category_deferrals[category_deferrals]
    registry__category_dimensions[category_dimensions]
    registry__category_gaps[category_gaps]
    registry__category_license_tiers[category_license_tiers]
    registry__category_order[category_order]
    registry__category_preferred_signals[category_preferred_signals]
    registry__category_scoring_rules[category_scoring_rules]
    registry__category_stages[category_stages]
    registry__evidence_abstentions[evidence_abstentions]
    registry__license_aliases[license_aliases]
    registry__model_families[model_families]
    registry__org_handles[org_handles]
    registry__organization_aliases[organization_aliases]
    registry__organizations[organizations]
    registry__product_aliases[product_aliases]
    registry__product_artifacts[product_artifacts]
    registry__product_categories[product_categories]
    registry__product_end_of_life[product_end_of_life]
    registry__product_lineage[product_lineage]
    registry__product_openness_evidence[product_openness_evidence]
    registry__product_organizations[product_organizations]
    registry__product_pages[product_pages]
    registry__product_score_notes[product_score_notes]
    registry__product_score_sources[product_score_sources]
    registry__product_scores[product_scores]
    registry__products[products]
    registry__publish_loads[publish_loads]
    registry__resolution_ledger[resolution_ledger]
    registry__tail_products[tail_products]
  end
  SRC --> registry__adoption_aggregation_rules
  SRC --> registry__adoption_bands
  SRC --> registry__adoption_route_band_sets
  SRC --> registry__adoption_route_scopes
  SRC --> registry__adoption_routes
  SRC --> registry__artifact_main_products
  SRC --> registry__categories
  SRC --> registry__category_deferrals
  SRC --> registry__category_dimensions
  SRC --> registry__category_gaps
  SRC --> registry__category_license_tiers
  SRC --> registry__category_order
  SRC --> registry__category_preferred_signals
  SRC --> registry__category_scoring_rules
  SRC --> registry__category_stages
  SRC --> registry__evidence_abstentions
  SRC --> registry__license_aliases
  SRC --> registry__model_families
  SRC --> registry__org_handles
  SRC --> registry__organization_aliases
  SRC --> registry__organizations
  SRC --> registry__product_aliases
  SRC --> registry__product_artifacts
  SRC --> registry__product_categories
  SRC --> registry__product_end_of_life
  SRC --> registry__product_lineage
  SRC --> registry__product_openness_evidence
  SRC --> registry__product_organizations
  SRC --> registry__product_pages
  SRC --> registry__product_score_notes
  SRC --> registry__product_score_sources
  SRC --> registry__product_scores
  SRC --> registry__products
  SRC --> registry__resolution_ledger
  SRC --> registry__tail_products
  observations__product_adoption_current --> evaluation__product_adoption_measurements
  registry__product_artifacts --> observations__product_adoption_current
  class observations__product_adoption_baseline staged;
  class observations__source_runs staged;
  class registry__artifact_main_products staged;
  class registry__axis_assessments staged;
  class registry__category_gaps staged;
  class registry__category_order staged;
  class registry__category_preferred_signals staged;
  class registry__category_stages staged;
  class registry__model_families staged;
  class registry__org_handles staged;
  class registry__organization_aliases staged;
  class registry__product_aliases staged;
  class registry__product_end_of_life staged;
  class registry__product_pages staged;
  class registry__product_score_notes staged;
  class registry__publish_loads staged;
  class registry__resolution_ledger staged;
  class registry__tail_products dormant;
  classDef src fill:#def;
  classDef staged stroke-dasharray: 4 3;
  classDef dormant opacity:0.5;
```

### View 2 — Runtime dependencies (dependencies.yaml → map computation)

```mermaid
graph LR
  currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep --> currentai__int_candidates__new_candidates[currentai.int_candidates.new_candidates]:::dep
  currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep --> currentai__discovery__raw_linked_artifact_stats[currentai.discovery.raw_linked_artifact_stats]:::dep
  currentai__discovery__raw_arxiv[currentai.discovery.raw_arxiv]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_arxiv[currentai.discovery.raw_arxiv]:::dep --> currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep
  currentai__discovery__raw_github_search[currentai.discovery.raw_github_search]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_github_search[currentai.discovery.raw_github_search]:::dep --> currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep
  currentai__discovery__raw_hf_daily_papers[currentai.discovery.raw_hf_daily_papers]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_hf_daily_papers[currentai.discovery.raw_hf_daily_papers]:::dep --> currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep
  currentai__discovery__raw_hf_models[currentai.discovery.raw_hf_models]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_hf_models[currentai.discovery.raw_hf_models]:::dep --> currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep
  currentai__discovery__raw_hn_stories[currentai.discovery.raw_hn_stories]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_hn_stories[currentai.discovery.raw_hn_stories]:::dep --> currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep
  currentai__discovery__raw_linked_artifact_stats[currentai.discovery.raw_linked_artifact_stats]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_reddit_mentions[currentai.discovery.raw_reddit_mentions]:::dep --> currentai__discovery__discovery_feed[currentai.discovery.discovery_feed]:::dep
  currentai__discovery__raw_reddit_mentions[currentai.discovery.raw_reddit_mentions]:::dep --> currentai__discovery__linked_artifact_candidates[currentai.discovery.linked_artifact_candidates]:::dep
  currentai__evidence__product_evidence[currentai.evidence.product_evidence]:::dep --> currentai__scores__openness_facts[currentai.scores.openness_facts]:::dep
  currentai__identity__artifact_identity_edges[currentai.identity.artifact_identity_edges]:::dep --> build/identity_eval__py[build/identity_eval.py]:::audit
  currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep --> currentai__identity__artifact_identity_edges[currentai.identity.artifact_identity_edges]:::dep
  currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep --> currentai__identity__candidates[currentai.identity.candidates]:::dep
  currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep --> currentai__identity__digest[currentai.identity.digest]:::dep
  currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep --> currentai__identity__equivalence_edges[currentai.identity.equivalence_edges]:::dep
  currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep --> currentai__identity__org_edges[currentai.identity.org_edges]:::dep
  currentai__identity__candidates[currentai.identity.candidates]:::dep --> currentai__identity__digest[currentai.identity.digest]:::dep
  currentai__identity__candidates[currentai.identity.candidates]:::dep --> currentai__identity__membership_edges[currentai.identity.membership_edges]:::dep
  currentai__identity__digest[currentai.identity.digest]:::dep --> build/identity_digest__py[build/identity_digest.py]:::audit
  currentai__identity__equivalence_edges[currentai.identity.equivalence_edges]:::dep --> build/identity_eval__py[build/identity_eval.py]:::audit
  currentai__identity__equivalence_edges[currentai.identity.equivalence_edges]:::dep --> currentai__identity__digest[currentai.identity.digest]:::dep
  currentai__identity__membership_edges[currentai.identity.membership_edges]:::dep --> build/identity_eval__py[build/identity_eval.py]:::audit
  currentai__identity__membership_edges[currentai.identity.membership_edges]:::dep --> currentai__identity__digest[currentai.identity.digest]:::dep
  currentai__identity__org_edges[currentai.identity.org_edges]:::dep --> build/identity_eval__py[build/identity_eval.py]:::audit
  currentai__identity__org_edges[currentai.identity.org_edges]:::dep --> currentai__identity__digest[currentai.identity.digest]:::dep
  currentai__int_candidates__new_candidates[currentai.int_candidates.new_candidates]:::dep --> currentai__proposals__proposals[currentai.proposals.proposals]:::dep
  currentai__int_source_checks__openness_source_checks[currentai.int_source_checks.openness_source_checks]:::dep --> currentai__proposals__proposals[currentai.proposals.proposals]:::dep
  currentai__language_representation__classification[currentai.language_representation.classification]:::dep --> build/language_codes__py[build/language_codes.py]:::audit
  currentai__language_representation__classification[currentai.language_representation.classification]:::dep --> build/language_representation__py[build/language_representation.py]:::audit
  currentai__language_representation__classification_src[currentai.language_representation.classification_src]:::dep --> currentai__language_representation__classification[currentai.language_representation.classification]:::dep
  currentai__language_representation__measurements[currentai.language_representation.measurements]:::dep --> currentai__language_representation__classification_src[currentai.language_representation.classification_src]:::dep
  currentai__language_representation__measurements_src[currentai.language_representation.measurements_src]:::dep --> currentai__language_representation__measurements[currentai.language_representation.measurements]:::dep
  currentai__ops_source_checks__batch_settings[currentai.ops_source_checks.batch_settings]:::dep --> currentai__int_source_checks__openness_source_checks[currentai.int_source_checks.openness_source_checks]:::dep
  currentai__osaimap_history__github_artifact_state[currentai.osaimap_history.github_artifact_state]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__osaimap_history__goodailist_repo_catalog[currentai.osaimap_history.goodailist_repo_catalog]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__osaimap_history__hfhub_model_universe[currentai.osaimap_history.hfhub_model_universe]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__osaimap_history__huggingface_artifact_state[currentai.osaimap_history.huggingface_artifact_state]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__osaimap_history__openrouter_models[currentai.osaimap_history.openrouter_models]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__osaimap_history__packages_package_metadata[currentai.osaimap_history.packages_package_metadata]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__proposals__proposals[currentai.proposals.proposals]:::dep --> build/proposals__py[build/proposals.py]:::audit
  currentai__scores__openness_computed[currentai.scores.openness_computed]:::dep --> build/apply_scores__py[build/apply_scores.py]:::audit
  currentai__scores__openness_computed[currentai.scores.openness_computed]:::dep --> build/check_parity__py[build/check_parity.py]:::audit
  currentai__scores__openness_facts[currentai.scores.openness_facts]:::dep --> currentai__scores__openness_computed[currentai.scores.openness_computed]:::dep
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> build/check_artifacts__py[build/check_artifacts.py]:::audit
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> build/check_channel_authority__py[build/check_channel_authority.py]:::audit
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> build/snapshot_counters__py[build/snapshot_counters.py]:::audit
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> currentai__evidence__product_evidence[currentai.evidence.product_evidence]:::dep
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> currentai__identity__artifact_identity_edges[currentai.identity.artifact_identity_edges]:::dep
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> currentai__observations__product_adoption_current[currentai.observations.product_adoption_current]
  currentai__signal_github__artifact_state[currentai.signal_github.artifact_state]:::dep --> currentai__osaimap_history__github_artifact_state[currentai.osaimap_history.github_artifact_state]:::dep
  currentai__signal_goodailist__repo_catalog[currentai.signal_goodailist.repo_catalog]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__signal_goodailist__repo_catalog[currentai.signal_goodailist.repo_catalog]:::dep --> currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep
  currentai__signal_goodailist__repo_catalog[currentai.signal_goodailist.repo_catalog]:::dep --> currentai__osaimap_history__goodailist_repo_catalog[currentai.osaimap_history.goodailist_repo_catalog]:::dep
  currentai__signal_hfhub__model_universe[currentai.signal_hfhub.model_universe]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__signal_hfhub__model_universe[currentai.signal_hfhub.model_universe]:::dep --> currentai__identity__artifact_nodes[currentai.identity.artifact_nodes]:::dep
  currentai__signal_hfhub__model_universe[currentai.signal_hfhub.model_universe]:::dep --> currentai__osaimap_history__hfhub_model_universe[currentai.osaimap_history.hfhub_model_universe]:::dep
  currentai__signal_huggingface__artifact_state[currentai.signal_huggingface.artifact_state]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__signal_huggingface__artifact_state[currentai.signal_huggingface.artifact_state]:::dep --> currentai__evidence__product_evidence[currentai.evidence.product_evidence]:::dep
  currentai__signal_huggingface__artifact_state[currentai.signal_huggingface.artifact_state]:::dep --> currentai__observations__product_adoption_current[currentai.observations.product_adoption_current]
  currentai__signal_huggingface__artifact_state[currentai.signal_huggingface.artifact_state]:::dep --> currentai__osaimap_history__huggingface_artifact_state[currentai.osaimap_history.huggingface_artifact_state]:::dep
  currentai__signal_openrouter__models[currentai.signal_openrouter.models]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__signal_openrouter__models[currentai.signal_openrouter.models]:::dep --> currentai__identity__candidates[currentai.identity.candidates]:::dep
  currentai__signal_openrouter__models[currentai.signal_openrouter.models]:::dep --> currentai__osaimap_history__openrouter_models[currentai.osaimap_history.openrouter_models]:::dep
  currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep --> build/check_artifacts__py[build/check_artifacts.py]:::audit
  currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep --> build/check_channel_authority__py[build/check_channel_authority.py]:::audit
  currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep --> currentai__observations__product_adoption_current[currentai.observations.product_adoption_current]
  currentai__signal_packages__downloads_daily[currentai.signal_packages.downloads_daily]:::dep --> currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep
  currentai__signal_packages__downloads_daily[currentai.signal_packages.downloads_daily]:::dep --> currentai__signal_packages__downloads_registry[currentai.signal_packages.downloads_registry]:::dep
  currentai__signal_packages__downloads_pypi[currentai.signal_packages.downloads_pypi]:::dep --> currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep
  currentai__signal_packages__downloads_registry[currentai.signal_packages.downloads_registry]:::dep --> currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep
  currentai__signal_packages__package_metadata[currentai.signal_packages.package_metadata]:::dep --> build/check_history_capture__py[build/check_history_capture.py]:::audit
  currentai__signal_packages__package_metadata[currentai.signal_packages.package_metadata]:::dep --> build/snapshot_counters__py[build/snapshot_counters.py]:::audit
  currentai__signal_packages__package_metadata[currentai.signal_packages.package_metadata]:::dep --> currentai__observations__product_adoption_current[currentai.observations.product_adoption_current]
  currentai__signal_packages__package_metadata[currentai.signal_packages.package_metadata]:::dep --> currentai__osaimap_history__packages_package_metadata[currentai.osaimap_history.packages_package_metadata]:::dep
  currentai__signal_packages__package_metadata[currentai.signal_packages.package_metadata]:::dep --> currentai__signal_packages__downloads[currentai.signal_packages.downloads]:::dep
  currentai__signal_semanticscholar__paper_citations[currentai.signal_semanticscholar.paper_citations]:::dep --> currentai__observations__product_adoption_current[currentai.observations.product_adoption_current]
  oso__pypi_downloads__daily_downloads_by_package[oso.pypi_downloads.daily_downloads_by_package]:::dep --> currentai__signal_packages__downloads_pypi[currentai.signal_packages.downloads_pypi]:::dep
  classDef dep fill:#eee;
  classDef audit fill:#ffd;
  classDef src fill:#def;
```

### View 3 — Compatibility / retirement appendix

```mermaid
graph LR
  none[no compatibility shims]:::src
  classDef compat stroke-width:3px;
  classDef src fill:#def;
```
