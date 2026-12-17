"""Studio services façade (split into core, exports, and library modules)."""

from .studio_core import (
    attach_studio_fields,
    build_dna,
    candidate_science,
    compare_runs,
    evidence_profile,
    predict_counterfactual,
    primary_candidate,
    replay_events,
    reproduce_compare,
)
from .studio_exports import certificate_html, certificate_markdown, certificate_report, repro_bundle
from .studio_library import (
    atlas_entries,
    build_challenges,
    build_connections,
    failed_archive,
    lineage_for_run,
)

__all__ = [
    "attach_studio_fields",
    "atlas_entries",
    "build_challenges",
    "build_connections",
    "build_dna",
    "candidate_science",
    "certificate_html",
    "certificate_markdown",
    "certificate_report",
    "compare_runs",
    "evidence_profile",
    "failed_archive",
    "lineage_for_run",
    "predict_counterfactual",
    "primary_candidate",
    "replay_events",
    "repro_bundle",
    "reproduce_compare",
]
