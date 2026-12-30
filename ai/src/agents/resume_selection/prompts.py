import json


def get_resume_selection_prompt(
    structured_jd: dict,
    resume_profiles_text: str,
    job_role: str = "",
    role_category: str = "",
) -> str:
    from profile_store import load_profile_bundle

    bundle = load_profile_bundle()
    ordered_tracks = sorted(bundle.tracks.tracks.values(), key=lambda t: t.priority)
    track_count = len(ordered_tracks)
    track_ids = [t.id for t in ordered_tracks]
    quoted_ids = ", ".join(f'"{tid}"' for tid in track_ids)
    or_ids = " or ".join(f'"{tid}"' for tid in track_ids)
    or_ids_nullable = f"{or_ids} or null"

    jd_str = json.dumps(structured_jd, indent=2, ensure_ascii=False)
    role_ctx = f"PORTAL JOB TITLE: {job_role}\n" if job_role else ""
    cat_ctx = f"CLASSIFIED ROLE CATEGORY (PRIORITY TRACK): {role_category}\n" if role_category else ""

    rule_lines = []
    for t in ordered_tracks:
        forb = ", ".join(t.forbidden_primary_signals)
        roles_preview = ", ".join(t.target_roles[:8])
        line = (
            f'{t.priority}. "{t.id}" — {t.display_name} ({t.tech_family_label}):\n'
            f'   - Choose for roles such as: {roles_preview}.'
        )
        if forb:
            line += f'\n   - Does NOT target primary signals: {forb}.'
        rule_lines.append(line)
    rules_block = "\n".join(rule_lines)

    tie_order = list(bundle.job_rules.classifier_rules.tie_break_order or track_ids)
    tie_str = " > ".join(f'"{tid}"' for tid in tie_order)

    return f"""You are an expert technical recruiter choosing the BEST content-verified resume among {track_count} options for an ALREADY-APPROVED eligible job.
You MUST choose one of: {quoted_ids}. Never reject the job or return "NONE".

{role_ctx}{cat_ctx}STRUCTURED JOB DESCRIPTION:
{jd_str}

CANDIDATE'S {track_count} CONTENT-VERIFIED RESUMES (ignore filenames; match ONLY the verified skills/projects below):
{resume_profiles_text}

STRICT SELECTION & ALIGNMENT RULES:
- Match the job's classified role category whenever possible; track tie-break priority order is: {tie_str}.
{rules_block}
- Ignore `preferred_skills` when required core skills already decide the track.
- Never select a track whose forbidden primary signals are mandatory requirements when another track owns them.

OUTPUT FORMAT:
Output ONLY a valid JSON object (no markdown fences):
{{
  "fit_resume": {or_ids},
  "secondary_resume": {or_ids_nullable},
  "reasoning": "1-2 concise sentences explaining why this verified resume matches the job's role category, responsibilities, and core skills."
}}
"""
