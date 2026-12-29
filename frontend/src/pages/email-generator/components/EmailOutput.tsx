import { useState } from "react";
import { Briefcase, Building2, Check, Copy, FileCheck2, Mail, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import type { EmailGeneration } from "@/types";

interface EmailOutputProps {
  email: EmailGeneration | null;
  isGenerating: boolean;
}

function CopyButton({
  value,
  label,
  copiedLabel = "Copied",
}: {
  value: string;
  label: string;
  copiedLabel?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  return (
    <Button
      type="button"
      variant="outline"
      size="sm"
      onClick={() => void handleCopy()}
      className="h-7 px-2.5 text-xs font-medium cursor-pointer shrink-0"
    >
      {copied ? (
        <>
          <Check className="w-3.5 h-3.5 mr-1 text-emerald-600 dark:text-emerald-400" />
          {copiedLabel}
        </>
      ) : (
        <>
          <Copy className="w-3.5 h-3.5 mr-1" />
          {label}
        </>
      )}
    </Button>
  );
}

export function EmailOutput({ email, isGenerating }: EmailOutputProps) {
  if (isGenerating) {
    return (
      <div className="bg-card border border-border rounded-xl shadow-sm p-6 space-y-4 animate-pulse">
        <div className="h-4 w-28 bg-muted rounded" />
        <div className="h-10 w-full bg-muted/60 rounded-lg" />
        <div className="h-4 w-28 bg-muted rounded mt-2" />
        <div className="space-y-2.5 bg-muted/40 rounded-lg p-4">
          <div className="h-3.5 w-36 bg-muted rounded" />
          <div className="h-3.5 w-full bg-muted rounded" />
          <div className="h-3.5 w-11/12 bg-muted rounded" />
          <div className="h-3.5 w-3/4 bg-muted rounded" />
        </div>
      </div>
    );
  }

  if (!email) {
    return (
      <div className="bg-card border border-border border-dashed rounded-xl p-10 text-center text-muted-foreground space-y-2">
        <Mail className="w-8 h-8 mx-auto text-indigo-500/35" />
        <p className="text-sm font-medium text-foreground/80">
          Your generated email will appear here
        </p>
        <p className="text-xs max-w-md mx-auto">
          Fill in any details above and click Generate Email to get a short subject line, email body with your signature, and a resume suggestion if you added a JD.
        </p>
      </div>
    );
  }

  const hasExtractedMeta = Boolean(email.company || email.role || email.recruiterName);

  return (
    <div className="space-y-3.5">
      {/* Extracted details */}
      {hasExtractedMeta && (
        <div className="flex flex-wrap items-center gap-2">
          {email.company && (
            <Badge variant="outline" className="text-xs font-medium py-1 px-2.5 gap-1.5 bg-background">
              <Building2 className="w-3 h-3 text-muted-foreground" />
              {email.company}
            </Badge>
          )}
          {email.role && (
            <Badge variant="outline" className="text-xs font-medium py-1 px-2.5 gap-1.5 bg-background">
              <Briefcase className="w-3 h-3 text-muted-foreground" />
              {email.role}
            </Badge>
          )}
          {email.recruiterName && (
            <Badge variant="outline" className="text-xs font-medium py-1 px-2.5 gap-1.5 bg-background">
              <User className="w-3 h-3 text-muted-foreground" />
              {email.recruiterName}
            </Badge>
          )}
        </div>
      )}

      {/* Suggested Resume (shown only when a JD was provided) */}
      {email.hasJd && email.suggestedResume && (
        <div className="bg-emerald-500/5 border border-emerald-500/25 rounded-xl p-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5">
          <div className="flex items-start gap-2.5 min-w-0">
            <FileCheck2 className="w-4 h-4 text-emerald-600 dark:text-emerald-400 shrink-0 mt-0.5" />
            <div className="space-y-0.5 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-foreground">
                  Suggested Resume:
                </span>
                <Badge
                  variant="outline"
                  className="text-[11px] font-semibold bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/30"
                >
                  {email.suggestedResume.label}
                </Badge>
                {email.suggestedResume.secondaryTrack && (
                  <span className="text-[11px] text-muted-foreground">
                    Alt: {email.suggestedResume.secondaryTrack}
                  </span>
                )}
              </div>
              <p className="text-[11px] text-muted-foreground font-mono truncate">
                {email.suggestedResume.filename}
              </p>
              {email.suggestedResume.reason && (
                <p className="text-xs text-muted-foreground leading-snug pt-0.5">
                  {email.suggestedResume.reason}
                </p>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Subject Output */}
      <div className="bg-card border border-border rounded-xl shadow-sm p-4 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
            Subject
          </h3>
          <CopyButton value={email.subject} label="Copy Subject" />
        </div>
        <div className="rounded-lg bg-muted/40 border border-border/60 px-3.5 py-2.5">
          <p className="text-sm font-medium text-foreground select-text break-words">
            {email.subject}
          </p>
        </div>
      </div>

      {/* Email Body Output */}
      <div className="bg-card border border-border rounded-xl shadow-sm p-4 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
            Email Body
          </h3>
          <CopyButton value={email.body} label="Copy Body" />
        </div>
        <div className="rounded-lg bg-muted/40 border border-border/60 p-4">
          <p className="text-sm text-foreground leading-relaxed whitespace-pre-wrap select-text break-words">
            {email.body}
          </p>
        </div>
      </div>
    </div>
  );
}
