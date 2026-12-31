import assert from "node:assert/strict";
import { analyzeJobUrl, extractPortalJobIdFromUrl } from "../jobDuplicateChecker.ts";
import {
  inferPortalNameFromUrl,
  inspectPortalPageSnapshot,
  validateJobCandidate,
  validateJobRules,
  type JobAiValidationSummary,
} from "../jobValidator.ts";

// 1. Cross-portal ID & canonical URL extraction (incl. Instahyre!)
assert.equal(extractPortalJobIdFromUrl("https://www.linkedin.com/jobs/view/software-engineer-4123456789/"), "4123456789");
assert.equal(extractPortalJobIdFromUrl("https://www.naukri.com/job-listings-backend-engineer-123456789012"), "123456789012");
assert.equal(extractPortalJobIdFromUrl("https://www.instahyre.com/job-345678-software-engineer-at-acme/"), "345678");
assert.equal(extractPortalJobIdFromUrl("https://www.instahyre.com/opportunity/abc123def/"), "abc123def");
assert.equal(extractPortalJobIdFromUrl("https://wellfound.com/jobs/2987654-full-stack-engineer"), "2987654-full-stack-engineer");
assert.equal(extractPortalJobIdFromUrl("https://cutshort.io/job/senior-python-dev-xyz123"), "senior-python-dev-xyz123");

const ihAnalyzed = analyzeJobUrl("https://www.instahyre.com/job-345678-software-engineer-at-acme/?utm_source=email");
assert.equal(ihAnalyzed.valid, true);
assert.equal(ihAnalyzed.portalJobId, "345678");
assert.ok(ihAnalyzed.canonicalKeys.includes("portal::instahyre::345678"));

// 2. Portal name inference across major platforms
assert.equal(inferPortalNameFromUrl("https://www.linkedin.com/jobs/view/1234567"), "LinkedIn");
assert.equal(inferPortalNameFromUrl("https://www.naukri.com/job-listings-foo-123456"), "Naukri");
assert.equal(inferPortalNameFromUrl("https://www.instahyre.com/job-12345-role/"), "Instahyre");
assert.equal(inferPortalNameFromUrl("https://wellfound.com/jobs/123-dev"), "Wellfound");
assert.equal(inferPortalNameFromUrl("https://cutshort.io/job/dev-123"), "Cutshort");
assert.equal(inferPortalNameFromUrl("https://boards.greenhouse.io/acme/jobs/123456"), "Greenhouse");
assert.equal(inferPortalNameFromUrl("https://jobs.lever.co/acme/abc-123"), "Lever");
assert.equal(inferPortalNameFromUrl("https://jobs.ashbyhq.com/acme/def-456"), "Ashby");
assert.equal(inferPortalNameFromUrl("https://acme.wd1.myworkdayjobs.com/careers/job/dev_R12345"), "Workday");

// 3. Centralized availability / closed / expired / already-applied / unverified classification
const activeAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/1",
  title: "Software Engineer at Acme",
  bodyText: "We are hiring a Software Engineer to build backend APIs with Python, FastAPI, PostgreSQL, and Docker in Pune.",
  hasApplyButton: true,
});
assert.equal(activeAvail.status, "available");
assert.equal(activeAvail.isAvailable, true);

const appliedAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/2",
  title: "Software Engineer at Acme",
  bodyText: "You have already applied to this job. We will review your profile shortly.",
  hasApplyButton: false,
});
assert.equal(appliedAvail.status, "already_applied");
assert.equal(appliedAvail.isAlreadyApplied, true);
assert.equal(appliedAvail.isAvailable, false);

const expiredAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/3",
  title: "Software Engineer",
  bodyText: "This job has expired and is no longer listed on our careers board.",
});
assert.equal(expiredAvail.status, "expired");
assert.equal(expiredAvail.isExpired, true);
assert.equal(expiredAvail.isAvailable, false);

const closedAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/4",
  title: "Software Engineer",
  bodyText: "No longer accepting applications for this role. Thank you for your interest in joining our team.",
});
assert.equal(closedAvail.status, "closed");
assert.equal(closedAvail.isClosed, true);
assert.equal(closedAvail.isAvailable, false);

const missingBtnAvail = inspectPortalPageSnapshot({
  url: "https://wellfound.com/jobs/999-test",
  title: "Backend Engineer",
  bodyText: "Build distributed microservices using Python, FastAPI, PostgreSQL, and Kubernetes for enterprise customers.",
  hasApplyButton: false,
});
assert.equal(missingBtnAvail.status, "unavailable", "Missing apply button must NOT be marked already applied");
assert.equal(missingBtnAvail.isAlreadyApplied, false);
assert.equal(missingBtnAvail.isAvailable, false);

const disabledBtnAvail = inspectPortalPageSnapshot({
  url: "https://wellfound.com/jobs/1000-test",
  title: "Backend Engineer",
  bodyText: "Build distributed microservices using Python, FastAPI, PostgreSQL, and Kubernetes for enterprise customers.",
  hasApplyButton: false,
  isApplyButtonDisabled: true,
});
assert.equal(disabledBtnAvail.status, "closed", "Disabled apply button without Applied label must NOT be marked already applied");
assert.equal(disabledBtnAvail.isAlreadyApplied, false);

const notFoundAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/404",
  title: "404 Page Not Found",
  bodyText: "The page you are looking for could not be found.",
  httpStatus: 404,
});
assert.equal(notFoundAvail.status, "unavailable");
assert.equal(notFoundAvail.isUnavailable, true);

const challengeAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/cf",
  title: "Just a moment...",
  bodyText: "Verify you are human before continuing.",
  httpStatus: 403,
});
assert.equal(challengeAvail.status, "unverified", "Anti-bot challenge must return unverified, never available or dead");
assert.equal(challengeAvail.isAvailable, null);
assert.equal(challengeAvail.skipped, true);

const staticOnlyAvail = inspectPortalPageSnapshot({
  url: "https://example.com/jobs/static",
  title: "Software Engineer at Acme",
  bodyText: "We are hiring a Software Engineer to build backend APIs with Python, FastAPI, PostgreSQL, and Docker in Pune.",
  httpStatus: 200,
});
assert.equal(staticOnlyAvail.status, "unverified", "Static HTML fetch without interactive apply control check must stay unverified");
assert.equal(staticOnlyAvail.isAvailable, null);

// 4. Centralized job rules validation
const blacklisted = validateJobRules({
  companyName: "Infosys",
  role: "Software Engineer",
  description: "Full time backend role",
});
assert.equal(blacklisted.passed, false);
assert.equal(blacklisted.isBlacklisted, true);

const internBlocked = validateJobRules({
  companyName: "Acme Corp",
  role: "Software Engineering Intern",
  employmentType: "Internship",
  description: "6 month internship",
});
assert.equal(internBlocked.passed, false);
assert.equal(internBlocked.employmentTypeAllowed, false);

const unpaidBlocked = validateJobRules({
  companyName: "Acme Corp",
  role: "Founding Engineer",
  salary: "Unpaid / equity only",
  description: "Build MVP",
});
assert.equal(unpaidBlocked.passed, false);
assert.equal(unpaidBlocked.isUnpaid, true);

const cleanRules = validateJobRules({
  companyName: "Anthropic",
  role: "AI Engineer",
  employmentType: "Full-time",
  salary: "Competitive",
  description: "Build LLM agentic systems.",
  requireCompany: true,
  requireDescription: true,
});
assert.equal(cleanRules.passed, true);

// 5. End-to-end validateJobCandidate verdict semantics
const makeAiStub = (eligible: boolean, score: number): JobAiValidationSummary => ({
  checked: true,
  isEligible: eligible,
  matchTier: eligible ? "HIGH" : "NO",
  roleCategory: eligible ? "AI" : "OTHER",
  selectedProfile: "AI",
  secondaryProfile: null,
  eligibilityReasoning: eligible ? "Strong fit" : "Missing required track",
  selectionReasoning: "Best match",
  jdMatchScore: score,
  selectionProbability: eligible ? 62.5 : 14.0,
  shortlistingChances: eligible ? "HIGH" : "LOW",
  matchedRole: "AI Engineer",
  matchedKeywords: ["Python"],
  missingKeywords: [],
  missingMandatory: [],
  criticalBlockers: [],
  appliedCaps: [],
  dimensionScores: { mandatory_skills: score },
  scoreExplanation: { scoring_version: "v2.1" },
  validationFlags: [],
});

async function runAsyncTests() {
  // Valid + verified + eligible -> canProceed = true
  const validRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "AI Engineer",
    jdText: "Build LangGraph agents with Python and FastAPI.",
    pageState: {
      url: "https://boards.greenhouse.io/anthropic/jobs/999999",
      title: "AI Engineer",
      bodyText: "Build LangGraph agents with Python and FastAPI in a full-time engineering role.",
      hasApplyButton: true,
    },
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(true, 88.5),
  });
  assert.equal(validRes.overallStatus, "valid");
  assert.equal(validRes.canProceed, true);
  assert.equal(validRes.aiEvaluation?.jdMatchScore, 88.5);

  // Unverified availability (no URL) -> canProceed = false
  const noUrlRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "AI Engineer",
    jdText: "Build LangGraph agents with Python and FastAPI.",
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(true, 88.5),
  });
  assert.equal(noUrlRes.overallStatus, "unverified");
  assert.equal(noUrlRes.canProceed, false);

  // Ineligible -> canProceed = false
  const ineligRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "Kernel Architect",
    jdText: "12+ years Linux kernel C.",
    pageState: {
      url: "https://boards.greenhouse.io/anthropic/jobs/888888",
      title: "Kernel Architect",
      bodyText: "We are hiring a Kernel Architect with 12+ years Linux kernel C experience for our systems team.",
      hasApplyButton: true,
    },
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(false, 22.0),
  });
  assert.equal(ineligRes.overallStatus, "ineligible");
  assert.equal(ineligRes.canProceed, false);

  // Expired overrides eligible AI result -> canProceed = false
  const expRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "AI Engineer",
    jdText: "Build LangGraph agents.",
    pageState: {
      url: "https://boards.greenhouse.io/anthropic/jobs/777777",
      title: "AI Engineer",
      bodyText: "This job has expired and is no longer accepting applications.",
    },
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(true, 90.0),
  });
  assert.equal(expRes.overallStatus, "expired");
  assert.equal(expRes.canProceed, false);

  // Already applied on page -> canProceed = false
  const appRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "AI Engineer",
    jdText: "Build LangGraph agents.",
    pageState: {
      url: "https://boards.greenhouse.io/anthropic/jobs/666666",
      title: "AI Engineer",
      bodyText: "You have already applied to this job. Check your email for updates.",
      hasApplyButton: false,
    },
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(true, 90.0),
  });
  assert.equal(appRes.overallStatus, "already_applied");
  assert.equal(appRes.canProceed, false);

  // Known DB status expired -> canProceed = false even if live fetch is unverified
  const dbExpRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "AI Engineer",
    jdText: "Build LangGraph agents.",
    requireLiveCheck: false,
    knownRecordStatus: "expired",
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(true, 90.0),
  });
  assert.equal(dbExpRes.overallStatus, "expired");
  assert.equal(dbExpRes.canProceed, false);

  // Rule blocked -> canProceed = false
  const blockedRes = await validateJobCandidate({
    companyName: "Infosys",
    role: "AI Engineer",
    jdText: "Build AI systems.",
    pageState: {
      url: "https://example.com/jobs/555555",
      title: "AI Engineer",
      bodyText: "Build AI systems with Python, FastAPI, LangGraph, and Docker in our full-time engineering team.",
      hasApplyButton: true,
    },
    runAiEvaluation: true,
    aiEvaluator: async () => makeAiStub(true, 92.0),
  });
  assert.equal(blockedRes.overallStatus, "blocked_by_rules");
  assert.equal(blockedRes.canProceed, false);

  // AI evaluator failure -> overallStatus = unverified, canProceed = false
  const aiFailRes = await validateJobCandidate({
    companyName: "Anthropic",
    role: "AI Engineer",
    jdText: "Build LangGraph agents.",
    pageState: {
      url: "https://boards.greenhouse.io/anthropic/jobs/444444",
      title: "AI Engineer",
      bodyText: "Build LangGraph agents with Python, FastAPI, and Docker for our AI platform engineering team.",
      hasApplyButton: true,
    },
    runAiEvaluation: true,
    aiEvaluator: async () => {
      throw new Error("AI service unreachable");
    },
  });
  assert.equal(aiFailRes.overallStatus, "unverified");
  assert.equal(aiFailRes.canProceed, false);
  assert.equal(aiFailRes.aiEvaluation?.checked, false);

  console.log("Backend jobValidator tests PASSED (all assertions green).");
}

await runAsyncTests();
