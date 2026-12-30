"""Centralized profile store for Jobora's single source of truth (`<repo>/profile/`)."""

from profile_store.computed import (
    compute_compensation_displays,
    compute_current_employer,
    compute_experience_summary,
    compute_owned_skill_index,
    compute_skill_evidence_graph,
    format_email_signature,
    format_resume_contact_line,
    is_blacklisted_company,
)
from profile_store.context_builder import (
    build_compact_profile_summary,
    build_full_evidence_profile,
    build_public_profile_markdown,
    build_public_snapshot,
    build_qa_sharing_slice,
)
from profile_store.grounding import verify_text_grounding
from profile_store.loader import (
    clear_profile_cache,
    get_all_resume_template_paths,
    get_master_resume_template_path,
    get_profile_hash,
    get_resume_template_path,
    load_profile_bundle,
    reload_profile,
)
from profile_store.models import ProfileBundle
from profile_store.paths import (
    get_core_dir,
    get_generated_dir,
    get_manifest_path,
    get_profile_root,
    get_repo_root,
    get_rules_dir,
    get_schemas_dir,
    get_templates_dir,
)
from profile_store.prompt_renderer import (
    CLOSED_WORLD_GROUNDING_HEADER,
    render_job_rules_summary,
    render_resume_bounds_summary,
    wrap_untrusted_xml,
)
from profile_store.resolver import MISSING_FIELD, resolve_ref

__all__ = [
    "CLOSED_WORLD_GROUNDING_HEADER",
    "MISSING_FIELD",
    "ProfileBundle",
    "build_compact_profile_summary",
    "build_full_evidence_profile",
    "build_public_profile_markdown",
    "build_public_snapshot",
    "build_qa_sharing_slice",
    "clear_profile_cache",
    "compute_compensation_displays",
    "compute_current_employer",
    "compute_experience_summary",
    "compute_owned_skill_index",
    "compute_skill_evidence_graph",
    "format_email_signature",
    "format_resume_contact_line",
    "get_all_resume_template_paths",
    "get_core_dir",
    "get_generated_dir",
    "get_manifest_path",
    "get_master_resume_template_path",
    "get_profile_hash",
    "get_profile_root",
    "get_repo_root",
    "get_resume_template_path",
    "get_rules_dir",
    "get_schemas_dir",
    "get_templates_dir",
    "is_blacklisted_company",
    "load_profile_bundle",
    "reload_profile",
    "render_job_rules_summary",
    "render_resume_bounds_summary",
    "resolve_ref",
    "verify_text_grounding",
    "wrap_untrusted_xml",
]
