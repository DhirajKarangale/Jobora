import React, { useMemo, useRef, useState } from "react";
import { Sparkles, Send, Building2, Briefcase, Link2, Hash, ShieldCheck } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Spinner } from "@/components/ui/spinner";
import { LoadingBar } from "@/components/LoadingState";
import { ErrorBanner } from "@/components/FeedbackStates";
import { JobValidationPanel } from "@/components/JobValidationPanel";
import { getApiErrorMessage } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { usePublicProfile } from "@/api/profile";
import { useValidateJob } from "@/api/jobValidation";
import type { JobValidationResult } from "@/types";

interface WorkflowComposerProps {
  onCreate: (payload: {
    jdText: string;
    company?: string;
    role?: string;
    jobUrl?: string;
    externalJobId?: string;
    skipValidation?: boolean;
  }) => Promise<void>;
  isCreating: boolean;
}

export function WorkflowComposer({ onCreate, isCreating }: WorkflowComposerProps) {
  const { data: publicProfile } = usePublicProfile();
  const minJdChars = publicProfile?.min_jd_chars ?? 30;
  const maxAttempts = publicProfile?.max_optimization_attempts ?? 3;
  const targetPages = publicProfile?.target_pages ?? 1;
  const [jdText, setJdText] = useState("");
  const [company, setCompany] = useState("");
  const [role, setRole] = useState("");
  const [jobUrl, setJobUrl] = useState("");
  const [externalJobId, setExternalJobId] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [validationResult, setValidationResult] = useState<JobValidationResult | null>(null);
  const [validatedFingerprint, setValidatedFingerprint] = useState<string | null>(null);
  const submittingRef = useRef(false);
  const validateJobMutation = useValidateJob();

  const trimmedLen = jdText.trim().length;
  const isValidating = validateJobMutation.isPending;
  const canValidate = (trimmedLen >= minJdChars || jobUrl.trim().length > 0 || externalJobId.trim().length > 0) && !isCreating && !isValidating;
  const canSubmit = trimmedLen >= minJdChars && !isCreating && !isValidating;

  const currentFingerprint = useMemo(
    () =>
      JSON.stringify({
        jdText: jdText.trim(),
        company: company.trim(),
        role: role.trim(),
        jobUrl: jobUrl.trim(),
        externalJobId: externalJobId.trim(),
      }),
    [jdText, company, role, jobUrl, externalJobId]
  );

  const isValidationCurrent = Boolean(validationResult && validatedFingerprint === currentFingerprint);
  const hasBlockingValidation = Boolean(isValidationCurrent && validationResult && !validationResult.canProceed);

  const runValidation = async (): Promise<JobValidationResult | null> => {
    setFormError(null);
    const result = await validateJobMutation.mutateAsync({
      jdText: jdText.trim() || undefined,
      company: company.trim() || undefined,
      role: role.trim() || undefined,
      jobUrl: jobUrl.trim() || undefined,
      externalJobId: externalJobId.trim() || undefined,
      requireLiveCheck: true,
      runAiEvaluation: trimmedLen >= minJdChars,
    });
    setValidationResult(result);
    setValidatedFingerprint(currentFingerprint);
    return result;
  };

  const handleValidateClick = async () => {
    if (!canValidate) return;
    try {
      await runValidation();
    } catch (err: unknown) {
      setFormError(getApiErrorMessage(err, "Failed to validate job."));
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || isCreating || isValidating) return;
    setFormError(null);
    if (trimmedLen < minJdChars) {
      setFormError(`Please paste the full job description (at least ${minJdChars} characters).`);
      return;
    }

    const snapshot = {
      jdText: jdText.trim(),
      company: company.trim() || undefined,
      role: role.trim() || undefined,
      jobUrl: jobUrl.trim() || undefined,
      externalJobId: externalJobId.trim() || undefined,
      skipValidation: isValidationCurrent,
    };
    const rawSnapshot = { jdText, company, role, jobUrl, externalJobId };

    submittingRef.current = true;
    // Clear immediately so the user gets instant feedback while the optimistic session appears.
    setJdText("");
    setCompany("");
    setRole("");
    setJobUrl("");
    setExternalJobId("");
    setValidationResult(null);
    setValidatedFingerprint(null);

    try {
      await onCreate(snapshot);
    } catch (err: unknown) {
      setJdText((cur) => cur || rawSnapshot.jdText);
      setCompany((cur) => cur || rawSnapshot.company);
      setRole((cur) => cur || rawSnapshot.role);
      setJobUrl((cur) => cur || rawSnapshot.jobUrl);
      setExternalJobId((cur) => cur || rawSnapshot.externalJobId);
      setFormError(
        getApiErrorMessage(err, "Failed to launch resume creation workflow.")
      );
    } finally {
      submittingRef.current = false;
    }
  };

  return (
    <Card className="relative border-indigo-500/20 bg-card/90 shadow-sm h-full flex flex-col overflow-hidden">
      {isCreating && <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />}
      <CardHeader className="pb-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-lg font-bold flex items-center gap-2">
              <Sparkles className="w-5 h-5 text-indigo-500" />
              New External Job Resume Workflow
            </CardTitle>
            <CardDescription className="text-xs mt-1">
              Paste any external job description below. Multiple workflows can be launched and run concurrently.
            </CardDescription>
          </div>
          <span className="text-[11px] font-medium text-muted-foreground tabular-nums">
            {jdText.length.toLocaleString()} chars
          </span>
        </div>
      </CardHeader>

      <CardContent className="flex-1 flex flex-col">
        <form onSubmit={handleSubmit} className="space-y-3.5 flex-1 flex flex-col">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="relative">
              <Briefcase className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <Input
                value={role}
                onChange={(e) => setRole(e.target.value)}
                placeholder="Role title (optional — auto-detected)"
                className="pl-8 h-9 text-xs"
                disabled={isCreating}
              />
            </div>
            <div className="relative">
              <Building2 className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <Input
                value={company}
                onChange={(e) => setCompany(e.target.value)}
                placeholder="Company name (optional — auto-detected)"
                className="pl-8 h-9 text-xs"
                disabled={isCreating || isValidating}
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="relative">
              <Link2 className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <Input
                value={jobUrl}
                onChange={(e) => setJobUrl(e.target.value)}
                placeholder="External portal URL (LinkedIn, Naukri, Instahyre, Wellfound...)"
                className="pl-8 h-9 text-xs"
                disabled={isCreating || isValidating}
              />
            </div>
            <div className="relative">
              <Hash className="w-3.5 h-3.5 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <Input
                value={externalJobId}
                onChange={(e) => setExternalJobId(e.target.value)}
                placeholder="Portal Job ID (optional — for dedup & applied check)"
                className="pl-8 h-9 text-xs"
                disabled={isCreating || isValidating}
              />
            </div>
          </div>

          <Textarea
            value={jdText}
            onChange={(e) => {
              setJdText(e.target.value);
              if (formError) setFormError(null);
            }}
            placeholder="Paste the complete external Job Description here (responsibilities, required skills, experience, qualifications, location)..."
            className="min-h-[160px] flex-1 max-h-[300px] resize-y text-xs sm:text-sm leading-relaxed bg-background/70"
            disabled={isCreating}
          />

          {formError && <ErrorBanner variant="inline" message={formError} />}

          {isValidationCurrent && validationResult && (
            <JobValidationPanel
              result={validationResult}
              onRevalidate={() => void handleValidateClick()}
              isRevalidating={isValidating}
            />
          )}

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1 mt-auto">
            <p className="text-[11px] text-muted-foreground">
              Validate → Eligibility → Selection → Eval → ≤{maxAttempts} Critic/Optimize → {targetPages}-Page PDF
            </p>
            <div className="flex flex-wrap items-center gap-2 shrink-0">
              <Button
                type="button"
                variant="outline"
                disabled={!canValidate}
                onClick={() => void handleValidateClick()}
                className="h-9 px-3.5 text-xs font-semibold rounded-lg cursor-pointer"
              >
                {isValidating ? (
                  <>
                    <Spinner size="sm" className="mr-1.5" label="Validating job" />
                    Validating...
                  </>
                ) : (
                  <>
                    <ShieldCheck className="w-4 h-4 mr-1.5 text-indigo-500" />
                    Validate Job
                  </>
                )}
              </Button>
              <Button
                type="submit"
                disabled={!canSubmit}
                className="bg-gradient-to-r from-indigo-600 via-purple-600 to-indigo-600 hover:from-indigo-500 hover:to-purple-500 text-white font-semibold h-9 px-5 rounded-lg shadow-sm cursor-pointer disabled:cursor-not-allowed shrink-0"
              >
                {isCreating ? (
                  <>
                    <Spinner size="md" className="mr-2" label="Launching workflow" />
                    Launching...
                  </>
                ) : (
                  <>
                    <Send className="w-4 h-4 mr-2" />
                    {hasBlockingValidation ? "Proceed Anyway" : "Start Resume Creation"}
                  </>
                )}
              </Button>
            </div>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
