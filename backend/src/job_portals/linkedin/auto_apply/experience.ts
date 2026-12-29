import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import {
  type SectionConfig,
  clickSectionSave,
  fillSectionDateControls,
  fillSectionTextField,
  getSectionState,
  removeLastSectionEntry,
  resolveSectionErrors,
} from "./sectionResolver.ts";

import { getPrimaryRole, loadProfileBundle } from "../../../profile/loader.ts";

/**
 * Fills missing/invalid fields on an open Work Experience inline editor and clicks Save.
 */
async function fillAndSaveExperienceForm(page: Page): Promise<boolean> {
  try {
    const bundle = loadProfileBundle();
    const role = getPrimaryRole(bundle);
    const [startYear, startMonthRaw] = role.start_date.split("-");
    const startMonth = String(Number(startMonthRaw));
    const now = new Date();
    const endMonth = role.is_current ? String(now.getMonth() + 1) : String(Number((role.end_date ?? role.start_date).split("-")[1]));
    const endYear = role.is_current ? String(now.getFullYear()) : (role.end_date ?? role.start_date).split("-")[0];

    await fillSectionTextField(page, "\\byour\\s+title\\b|\\bjob\\s+title\\b|\\btitle\\b", role.base_title);
    await fillSectionTextField(page, "\\bcompany\\b|\\bemployer\\b", role.company, { isTypeahead: true });
    await fillSectionDateControls(page, startMonth, startYear, endMonth, endYear, role.is_current);
    await fillSectionTextField(page, "\\bcity\\b|\\blocation\\b", role.resume_location, { isTypeahead: true });
    await delay(300);

    const saved = await clickSectionSave(page);
    if (saved) return true;

    // Retry once overwriting errored date/city fields if validation still blocked Save
    await fillSectionTextField(page, "\\bcity\\b|\\blocation\\b", bundle.identity.current_location.country, { isTypeahead: true, forceOverwrite: true });
    await fillSectionDateControls(page, startMonth, startYear, endMonth, endYear, role.is_current);
    return await clickSectionSave(page);
  } catch (err) {
    console.error("[LinkedIn AutoApply] Error filling Work Experience form:", err);
    return false;
  }
}

const EXPERIENCE_CONFIG: SectionConfig = {
  label: "Work Experience",
  headingRegexStr: "^(?:work\\s+experience(?:\\s*\\([^)]*\\))?|edit\\s+experience)$",
  deleteBtnText: "delete experience",
  addBtnKeywords: ["add work experience", "add experience"],
  editBtnAriaToken: "xperience",
  fillAndSaveOpenForm: fillAndSaveExperienceForm,
};

/**
 * Checks if the current modal step is the Work Experience section.
 */
export async function isWorkExperienceStep(page: Page): Promise<boolean> {
  const state = await getSectionState(page, EXPERIENCE_CONFIG);
  return state.isStep;
}

/**
 * Checks if there are validation errors or open incomplete forms in the Work Experience section.
 */
export async function hasWorkExperienceErrors(page: Page): Promise<boolean> {
  const state = await getSectionState(page, EXPERIENCE_CONFIG);
  return state.isStep && state.hasErrors;
}

/**
 * Removes the last work experience entry and confirms the "Remove" popup.
 */
export async function removeLastExperience(page: Page): Promise<boolean> {
  return removeLastSectionEntry(page, EXPERIENCE_CONFIG);
}

/**
 * Resolves work experience errors (removing duplicate extra entries or populating & saving the remaining entry).
 */
export async function handleWorkExperienceErrors(page: Page): Promise<{ success: boolean; isSubmit: boolean }> {
  return resolveSectionErrors(page, EXPERIENCE_CONFIG);
}
