import React, { useRef, useState } from "react";
import { Sparkles, Send, Building2, Briefcase } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Spinner } from "@/components/ui/spinner";
import { LoadingBar } from "@/components/LoadingState";
import { ErrorBanner } from "@/components/FeedbackStates";
import { getApiErrorMessage } from "@/lib/utils";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { usePublicProfile } from "@/api/profile";

interface WorkflowComposerProps {
  onCreate: (payload: { jdText: string; company?: string; role?: string }) => Promise<void>;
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
  const [formError, setFormError] = useState<string | null>(null);
  const submittingRef = useRef(false);

  const trimmedLen = jdText.trim().length;
  const canSubmit = trimmedLen >= minJdChars && !isCreating;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (submittingRef.current || isCreating) return;
    setFormError(null);
    if (trimmedLen < minJdChars) {
      setFormError(`Please paste the full job description (at least ${minJdChars} characters).`);
      return;
    }

    submittingRef.current = true;
    try {
      await onCreate({
        jdText: jdText.trim(),
        company: company.trim() || undefined,
        role: role.trim() || undefined,
      });
      setJdText("");
      setCompany("");
      setRole("");
    } catch (err: unknown) {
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
                disabled={isCreating}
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

          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-1 mt-auto">
            <p className="text-[11px] text-muted-foreground">
              Eligibility → Selection → Eval → ≤{maxAttempts} Critic/Optimize → {targetPages}-Page PDF
            </p>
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
                  Start Resume Creation
                </>
              )}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
