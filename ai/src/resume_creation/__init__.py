from resume_creation.filters import (
    JOB_PORTAL_DOMAINS,
    check_direct_company_apply_link,
    has_direct_company_apply_link,
)
from resume_creation.latex_to_pdf import (
    apply_layout_tightening,
    compile_latex_to_pdf,
    ensure_tinytex_ready,
    get_pdf_page_count,
)
from resume_creation.manager import (
    DEFAULT_GENERATED_RESUMES_DIR,
    build_resume_filename,
    ensure_resume_path_column,
    get_generated_resumes_dir,
    persist_resume_metadata,
    persist_resume_path,
    resume_file_exists,
    save_generated_resume,
)
from resume_creation.matching import (
    compute_deterministic_keyword_overlap,
    evaluate_resume_match,
    fetch_job_information,
    fetch_job_information_from_db,
    get_resume_file_path,
    list_available_resumes,
    load_resume_latex,
    select_and_match_resume,
)
from resume_creation.models import (
    MAX_OPTIMIZATION_ATTEMPTS,
    TARGET_MATCH_SCORE,
    PdfBuildResult,
    ResumeCandidate,
    ResumeCreationResult,
    ResumeMatchEvaluation,
)
from resume_creation.optimizer import (
    extract_latex_document,
    find_hallucinated_terms,
    optimize_resume_latex,
    repair_resume_latex_with_llm,
    tighten_resume_latex_with_llm,
    validate_latex_structure,
)
from resume_creation.rules_validator import (
    RESUME_RULES_PATH,
    extract_pdf_text,
    load_resume_creation_rules,
    validate_latex_against_rules,
    validate_pdf_against_rules,
)
from resume_creation.projects_catalog import (
    CatalogProject,
    build_project_catalog_prompt_payload,
    get_project_catalog,
    lookup_catalog_project,
)
from resume_creation.template import (
    ResumeContentSlots,
    ResumeTemplate,
    markdown_inline_to_latex,
    parse_resume_template,
    render_template_latex,
)
from resume_creation.pipeline import run_resume_creation_pipeline
from resume_creation.reevaluation import is_better_candidate, optimize_and_reevaluate

__all__ = [
    "TARGET_MATCH_SCORE",
    "MAX_OPTIMIZATION_ATTEMPTS",
    "DEFAULT_GENERATED_RESUMES_DIR",
    "JOB_PORTAL_DOMAINS",
    "check_direct_company_apply_link",
    "has_direct_company_apply_link",
    "ResumeMatchEvaluation",
    "PdfBuildResult",
    "ResumeCandidate",
    "ResumeCreationResult",
    "get_resume_file_path",
    "list_available_resumes",
    "load_resume_latex",
    "fetch_job_information",
    "fetch_job_information_from_db",
    "compute_deterministic_keyword_overlap",
    "evaluate_resume_match",
    "select_and_match_resume",
    "extract_latex_document",
    "find_hallucinated_terms",
    "validate_latex_structure",
    "optimize_resume_latex",
    "repair_resume_latex_with_llm",
    "tighten_resume_latex_with_llm",
    "RESUME_RULES_PATH",
    "load_resume_creation_rules",
    "validate_latex_against_rules",
    "extract_pdf_text",
    "validate_pdf_against_rules",
    "PROJECT_CATALOG",
    "CatalogProject",
    "get_project_catalog",
    "lookup_catalog_project",
    "build_project_catalog_prompt_payload",
    "ResumeContentSlots",
    "ResumeTemplate",
    "markdown_inline_to_latex",
    "parse_resume_template",
    "render_template_latex",
    "ensure_tinytex_ready",
    "get_pdf_page_count",
    "apply_layout_tightening",
    "compile_latex_to_pdf",
    "is_better_candidate",
    "optimize_and_reevaluate",
    "get_generated_resumes_dir",
    "build_resume_filename",
    "save_generated_resume",
    "resume_file_exists",
    "ensure_resume_path_column",
    "persist_resume_metadata",
    "persist_resume_path",
    "run_resume_creation_pipeline",
]


def __getattr__(name: str):
    if name == "PROJECT_CATALOG":
        return get_project_catalog()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
