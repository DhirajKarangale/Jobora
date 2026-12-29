import { type Page } from "puppeteer-core";
import { setTimeout as delay } from "node:timers/promises";
import {
  type SectionConfig,
  clickSectionSave,
  fillSectionDateControls,
  fillSectionSelectByLabel,
  fillSectionTextField,
  getSectionState,
  removeLastSectionEntry,
  resolveSectionErrors,
} from "./sectionResolver.ts";

import { getEducationEntry } from "../../../profile/loader.ts";

/**
 * Fills missing/invalid fields on an open Education inline editor and clicks Save.
 */
async function fillAndSaveEducationForm(page: Page): Promise<boolean> {
  try {
    const edu = getEducationEntry();
    const [startYear, startMonthRaw] = edu.start_date.split("-");
    const [endYear, endMonthRaw] = edu.end_date.split("-");
    const startMonth = String(Number(startMonthRaw));
    const endMonth = String(Number(endMonthRaw));
    const degreeBase = edu.degree_full.split(" in ")[0] || edu.degree_full;

    await fillSectionSelectByLabel(page, "\\bschool\\b|\\buniversity\\b|\\bcollege\\b|\\binstitution\\b", edu.university_aliases);
    await fillSectionTextField(page, "\\bschool\\b|\\buniversity\\b|\\bcollege\\b|\\binstitution\\b", edu.university, {
      isTypeahead: true,
    });

    await fillSectionSelectByLabel(page, "\\bdegree\\b", [...edu.degree_options, degreeBase, edu.degree_short]);
    await fillSectionTextField(page, "\\bdegree\\b", degreeBase);

    await fillSectionSelectByLabel(page, "field\\s+of\\s+study|\\bmajor\\b|\\bdiscipline\\b|\\bspecialization\\b", edu.field_options);
    await fillSectionTextField(page, "field\\s+of\\s+study|\\bmajor\\b|\\bdiscipline\\b|\\bspecialization\\b", edu.field_of_study);

    await fillSectionDateControls(page, startMonth, startYear, endMonth, endYear, false);
    await delay(300);

    const saved = await clickSectionSave(page);
    if (saved) return true;

    // Fallback: overwrite any invalid School/Degree fields once if first Save kept errors
    await fillSectionSelectByLabel(page, "\\bschool\\b|\\buniversity\\b|\\bcollege\\b", [edu.university], true);
    await fillSectionSelectByLabel(page, "\\bdegree\\b", [...edu.degree_options, degreeBase], true);
    return await clickSectionSave(page);
  } catch (err) {
    console.error("[LinkedIn AutoApply] Error filling Education form:", err);
    return false;
  }
}

const EDUCATION_CONFIG: SectionConfig = {
  label: "Education",
  headingRegexStr: "^(?:education(?:\\s*\\([^)]*\\))?|edit\\s+education)$",
  deleteBtnText: "delete education",
  addBtnKeywords: ["add education"],
  editBtnAriaToken: "ducation",
  fillAndSaveOpenForm: fillAndSaveEducationForm,
};

/**
 * Checks if the current modal step is the Education section.
 */
export async function isEducationStep(page: Page): Promise<boolean> {
  const state = await getSectionState(page, EDUCATION_CONFIG);
  return state.isStep;
}

/**
 * Checks if there are validation errors or open incomplete forms in the Education section.
 */
export async function hasEducationErrors(page: Page): Promise<boolean> {
  const state = await getSectionState(page, EDUCATION_CONFIG);
  return state.isStep && state.hasErrors;
}

/**
 * Removes the last education entry and confirms the "Remove" popup.
 */
export async function removeLastEducation(page: Page): Promise<boolean> {
  return removeLastSectionEntry(page, EDUCATION_CONFIG);
}

/**
 * Resolves education errors (removing duplicate extra entries or populating & saving the remaining entry).
 */
export async function handleEducationErrors(page: Page): Promise<{ success: boolean; isSubmit: boolean }> {
  return resolveSectionErrors(page, EDUCATION_CONFIG);
}
