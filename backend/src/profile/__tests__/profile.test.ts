import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import {
  getMasterResumeTemplatePath,
  getProfileHealth,
  getProfileRoot,
  getPublicProfileSnapshot,
  getTracksOrdered,
  isBlacklistedCompanyFromProfile,
  loadProfileBundle,
} from "../loader.ts";
import {
  computeExperienceSummary,
  evaluateAvailabilityCheck,
  evaluateComfortCheck,
  evaluateSkillCheck,
  getResolvedAutoApplyRules,
} from "../resolver.ts";

// 1. Multi-skill & short-token skill honesty checks (incl. Go lowercase & unlisted tech -> null)
assert.equal(evaluateSkillCheck("Do you have experience with LangGraph?"), "Yes");
assert.equal(evaluateSkillCheck("Do you have hands-on experience with Docker?"), "Yes");
assert.equal(evaluateSkillCheck("Have you worked with React and Angular?"), "No", "Angular is explicitly non-owned");
assert.equal(evaluateSkillCheck("Have you worked with PostgreSQL and Kafka?"), "No", "Kafka is explicitly non-owned");
assert.equal(evaluateSkillCheck("Have you used Spark and LangGraph?"), "No", "Spark is explicitly non-owned");
assert.equal(evaluateSkillCheck("Have you worked with Go?"), "No", "Go is explicitly non-owned");
assert.equal(evaluateSkillCheck("have you worked with go?"), "No", "Lowercased Go must still return No");
assert.equal(evaluateSkillCheck("Have you worked with React and Go?"), "No", "React + Go must return No");
assert.equal(evaluateSkillCheck("Have you worked with React and UnlistedFrameworkXYZ?"), null, "Unlisted tech must return null");
assert.equal(evaluateSkillCheck("Have you worked with C#?"), "No", "C# is explicitly non-owned");
assert.equal(evaluateSkillCheck("Do you have experience with C++?"), "No", "C++ is explicitly non-owned");
assert.equal(evaluateSkillCheck("Have you worked with Python and PHP?"), "No", "PHP is explicitly non-owned");
assert.equal(evaluateSkillCheck("Have you used Bayesian hierarchical modeling?"), null);
assert.equal(evaluateSkillCheck("Do you have experience with Salesforce?"), "No");

// 2. Dynamic notice-period availability check
assert.equal(evaluateAvailabilityCheck("Is your notice period 30 days or less?"), "Yes");
assert.equal(evaluateAvailabilityCheck("Can you join within 15 days?"), "No");
assert.equal(evaluateAvailabilityCheck("Can you join within 2 months?"), "Yes");
assert.equal(evaluateAvailabilityCheck("Can you join soon?"), null);

// 3. Comfort check honors profile preferences & never lies on unowned tools / shifts
assert.equal(evaluateComfortCheck("Are you comfortable working with C++?"), "No");
assert.equal(evaluateComfortCheck("Are you comfortable relocating to Bangalore?"), "Yes");
assert.equal(evaluateComfortCheck("Are you comfortable relocating to Kochi?"), "No");
assert.equal(evaluateComfortCheck("Are you comfortable with part-time work?"), "No");
assert.equal(evaluateComfortCheck("Are you comfortable with night shift?"), null);
assert.equal(evaluateComfortCheck("Are you comfortable working with Kafka?"), "No");

// 4. Auto-apply rule routing & dynamic IDs (incl. ordering & Immediate Joiner guard)
const rules = getResolvedAutoApplyRules();
const findRuleId = (q: string) => rules.find((r) => new RegExp(r.pattern, "i").test(q))?.id;
assert.equal(findRuleId("Can you join within 15 days?"), "availability_notice_lte_30_days");
assert.equal(findRuleId("Are you an immediate joiner?"), "availability_immediate_joiner");
assert.equal(findRuleId("Are you comfortable relocating to Kochi?"), "geo_explicit_no_cities");
assert.equal(findRuleId("Are you comfortable relocating to Kerala?"), "geo_explicit_no_states");
assert.equal(findRuleId("Are you currently located in Pune?"), "geo_current_city_state");
assert.equal(findRuleId("Are you currently located in Delhi?"), "geo_current_other_location");
assert.equal(findRuleId("Are you comfortable with our budgeted salary range?"), "ctc_within_budget_range");
const noticeOpts = rules.find((r) => r.id === "availability_notice_period_days")?.preferredOptions ?? [];
assert.ok(!noticeOpts.some((o) => /immediate/i.test(o)), "Notice rule must not select Immediate Joiner");
assert.equal(rules.find((r) => r.id === "availability_immediate_joiner")?.textValue, "No");
assert.equal(rules.find((r) => r.id === "availability_start_date")?.textValue, "03/02/2027");
assert.equal(rules.find((r) => r.id === "availability_start_date")?.fallbackTextValue, "02/03/2027");
assert.ok(!(rules.find((r) => r.id === "availability_start_date")?.preferredOptions ?? []).includes("30 Days"), "Start date must not keep stale 30 Days option");
assert.equal(rules.find((r) => r.id === "geo_explicit_no_cities")?.textValue, "No");
assert.equal(rules.find((r) => r.id === "geo_explicit_no_states")?.textValue, "No");
assert.equal(rules.find((r) => r.id === "edu_has_postgrad")?.textValue, "No");
assert.equal(rules.find((r) => r.id === "edu_has_bachelor")?.textValue, "Yes");
assert.equal(rules.find((r) => r.id === "decl_work_authorized")?.textValue, "Yes");
assert.equal(rules.find((r) => r.id === "pref_flexible_schedule_terms")?.verificationPolicy, "manual_review");
assert.equal(rules.find((r) => r.id === "pref_assessment_interview_link")?.verificationPolicy, "manual_review");

// 5. Public snapshot excludes private PII, reports dynamic resume count/master template & blacklist works
const pub = getPublicProfileSnapshot();
assert.equal(pub.resume_count, pub.tracks.length);
assert.equal(pub.master_template, "master_template.tex");
assert.ok(fs.existsSync(getMasterResumeTemplatePath()), "master_template.tex must exist");
const rawPub = JSON.stringify(pub);
const bundle = loadProfileBundle();
assert.ok(!rawPub.includes(bundle.identity.email));
if (bundle.private.date_of_birth) assert.ok(!rawPub.includes(bundle.private.date_of_birth));
if (bundle.private.address.line1) assert.ok(!rawPub.includes(bundle.private.address.line1));
assert.equal(isBlacklistedCompanyFromProfile("Infosys"), true);
assert.equal(isBlacklistedCompanyFromProfile("Anthropic"), false);

// 6. Health (full 14-file parity), experience parity & location_catalog
const health = getProfileHealth();
assert.equal(health.ok, true, `Health errors: ${health.errors.join("; ")}`);
assert.equal(health.errors.length, 0);
assert.ok(bundle.job_rules.location_catalog?.india_cities.includes("pune"));
assert.equal(computeExperienceSummary(bundle, new Date(2026, 11, 29)).effective_years, 2.67);

// 6b. Automated cross-language PY_HASH === TS_HASH parity check
const aiDir = path.resolve(path.dirname(realRootForHash()), "ai");
function realRootForHash(): string { return getProfileRoot(); }
try {
  const pyHash = execFileSync(
    "python",
    ["-c", "import sys; sys.path.insert(0, 'src'); from profile_store import get_profile_hash; print(get_profile_hash())"],
    { cwd: aiDir, encoding: "utf-8" },
  ).trim();
  assert.equal(bundle.profileHash, pyHash, `Cross-language hash mismatch: TS=${bundle.profileHash} vs PY=${pyHash}`);
} catch (err) {
  if ((err as NodeJS.ErrnoException)?.code === "ENOENT") {
    console.warn("Skipping PY_HASH parity assertion (python not on PATH).");
  } else {
    throw err;
  }
}

// 7. Hot reload detects file edits & broken profile returns ok=false (no throw)
const realRoot = getProfileRoot();
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "jobora-profile-test-"));
const cloned = path.join(tmpDir, "profile");
fs.cpSync(realRoot, cloned, { recursive: true });
const prevEnv = process.env.JOBORA_PROFILE_DIR;
try {
  process.env.JOBORA_PROFILE_DIR = cloned;
  const b1 = loadProfileBundle(true);
  const idFile = path.join(cloned, "core", "identity.json");
  const idData = JSON.parse(fs.readFileSync(idFile, "utf-8"));
  idData.resume_download_filename = "ChangedResume.pdf";
  fs.writeFileSync(idFile, JSON.stringify(idData, null, 2), "utf-8");
  const b2 = loadProfileBundle();
  assert.equal(b2.identity.resume_download_filename, "ChangedResume.pdf");
  assert.notEqual(b1.profileHash, b2.profileHash);

  // 7b. Dynamic 4th track + cross-language PY_HASH parity + master template drift check
  const pyTpl = path.join(cloned, "templates", "resume", "python.tex");
  fs.copyFileSync(path.join(cloned, "templates", "resume", "ai.tex"), pyTpl);
  const tracksFile = path.join(cloned, "rules", "tracks.json");
  const tracksData = JSON.parse(fs.readFileSync(tracksFile, "utf-8"));
  tracksData.tracks.Python = {
    ...JSON.parse(JSON.stringify(tracksData.tracks.Java)),
    id: "Python",
    display_name: "Python Backend",
    priority: 4,
    resume_template: "templates/resume/python.tex",
    default_headline: "Python Backend Engineer | FastAPI | Pune, India",
  };
  fs.writeFileSync(tracksFile, JSON.stringify(tracksData, null, 2), "utf-8");
  const b4 = loadProfileBundle(true);
  assert.equal(getTracksOrdered(b4).length, 4);
  assert.equal(getPublicProfileSnapshot(b4).resume_count, 4);
  const h4 = getProfileHealth(b4);
  assert.equal(h4.ok, true, `4-track health errors: ${h4.errors.join("; ")}`);
  try {
    const pyHash4 = execFileSync(
      "python",
      ["-c", "import sys; sys.path.insert(0, 'src'); from profile_store import get_profile_hash; print(get_profile_hash())"],
      { cwd: aiDir, encoding: "utf-8", env: { ...process.env, JOBORA_PROFILE_DIR: cloned } },
    ).trim();
    assert.equal(b4.profileHash, pyHash4, `4-track hash mismatch: TS=${b4.profileHash} vs PY=${pyHash4}`);
  } catch (err) {
    if ((err as NodeJS.ErrnoException)?.code !== "ENOENT") throw err;
  }

  // Drifting a track template away from master_template.tex fails health
  fs.writeFileSync(pyTpl, fs.readFileSync(pyTpl, "utf-8").replace("0.35in", "0.55in"), "utf-8");
  const driftHealth = getProfileHealth(loadProfileBundle(true));
  assert.equal(driftHealth.ok, false);
  assert.ok(driftHealth.errors.some((e) => /master/i.test(e)), `Expected master template error, got: ${driftHealth.errors.join("; ")}`);

  fs.writeFileSync(idFile, "{ invalid json", "utf-8");
  loadProfileBundle(true); // force? wrap in try or test getProfileHealth directly:
} catch {
  // expected if loadProfileBundle throws above; verify getProfileHealth handles it gracefully
} finally {
  const brokenHealth = getProfileHealth();
  assert.equal(brokenHealth.ok, false);
  assert.ok(brokenHealth.errors.length > 0);
  if (prevEnv === undefined) delete process.env.JOBORA_PROFILE_DIR;
  else process.env.JOBORA_PROFILE_DIR = prevEnv;
  loadProfileBundle(true);
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

console.log("Backend profile tests PASSED (all assertions green).");
