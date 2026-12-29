import { useState } from "react";
import { AlertCircle, Briefcase, Building2, Check, Copy, FileCheck2, Mail, RotateCcw, User } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { Spinner } from "@/components/ui/spinner";
import { LoadingBar, ThinkingDots } from "@/components/LoadingState";
import type { EmailGeneration } from "@/types";
import {
  copyFormattedEmailToClipboard,
  parseInlineSegments,
  splitEmailBodyAndSignature,
} from "../utils/formatEmail";

interface EmailOutputProps {
  email: EmailGeneration | null;
  onRetry?: () => void;
  isRetrying?: boolean;
  retryError?: string | null;
}

function CopyButton({
  onCopy,
  label,
  copiedLabel = "Copied",
  title,
}: {
  onCopy: () => Promise<void>;
  label: string;
  copiedLabel?: string;
  title?: string;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await onCopy();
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
      title={title}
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

function RichLine({ line, allowBold = true }: { line: string; allowBold?: boolean }) {
  const segments = parseInlineSegments(line);
  return (
    <>
      {segments.map((seg, i) => {
        if (seg.type === "link" && seg.href) {
          return (
            <a
              key={`${seg.href}-${i}`}
              href={seg.href}
              target="_blank"
              rel="noopener noreferrer"
              className="text-indigo-600 dark:text-indigo-400 hover:text-indigo-500 dark:hover:text-indigo-300 underline underline-offset-2 font-medium transition-colors"
            >
              {seg.text}
            </a>
          );
        }
        if (seg.type === "bold" && allowBold) {
          return (
            <strong key={i} className="font-semibold text-foreground">
              {seg.text}
            </strong>
          );
        }
        return <span key={i}>{seg.text}</span>;
      })}
    </>
  );
}

function FormattedEmailBody({ body }: { body: string }) {
  const { paragraphs, signatureLines } = splitEmailBodyAndSignature(body);

  return (
    <div className="space-y-3.5 text-[14px] leading-[1.65] text-foreground select-text break-words font-sans">
      {paragraphs.map((para, pIdx) => {
        const lines = para.split("\n");
        return (
          <p key={pIdx} className="text-foreground/95">
            {lines.map((line, lIdx) => (
              <span key={lIdx}>
                {lIdx > 0 && <br />}
                <RichLine line={line} allowBold />
              </span>
            ))}
          </p>
        );
      })}

      {signatureLines.length > 0 && (
        <div className="pt-3 mt-4 border-t border-border/50 space-y-0.5 text-[13.5px] leading-snug">
          {signatureLines.map((line, idx) => {
            const isLinks =
              line.includes("[Portfolio]") ||
              line.includes("[LinkedIn]") ||
              line.includes("http");
            const isPhone = /^\+?\d[\d\s\-()]{6,}$/.test(line);

            if (isPhone) {
              return (
                <p key={idx} className="text-muted-foreground tabular-nums">
                  {line}
                </p>
              );
            }
            if (isLinks) {
              const parts = line.split(/\s*\|\s*/);
              return (
                <p key={idx} className="pt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
                  {parts.map((part, partIdx) => (
                    <span key={partIdx} className="inline-flex items-center gap-2">
                      {partIdx > 0 && (
                        <span className="text-muted-foreground/50 select-none">|</span>
                      )}
                      <RichLine line={part} allowBold={false} />
                    </span>
                  ))}
                </p>
              );
            }
            return (
              <p key={idx} className="text-foreground/90">
                <RichLine line={line} allowBold={false} />
              </p>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function EmailOutput({ email, onRetry, isRetrying, retryError }: EmailOutputProps) {
  if (!email) {
    return (
      <div className="bg-card border border-border border-dashed rounded-xl p-10 text-center text-muted-foreground space-y-2">
        <Mail className="w-8 h-8 mx-auto text-indigo-500/35" />
        <p className="text-sm font-medium text-foreground/80">
          Your generated email will appear here
        </p>
        <p className="text-xs max-w-md mx-auto">
          Fill in any details above and click Generate Email to create a new session with a short subject line, formatted email body with clickable signature links, and a resume suggestion if you added a JD.
        </p>
      </div>
    );
  }

  if (email.status === "generating") {
    return (
      <div
        role="status"
        aria-label="Generating email"
        className="relative bg-card border border-indigo-500/30 rounded-xl shadow-sm p-6 space-y-4 overflow-hidden"
      >
        <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />
        <div className="space-y-1.5">
          <div className="flex items-center gap-2.5 text-sm font-semibold text-indigo-600 dark:text-indigo-400">
            <ThinkingDots />
            <span>Generating email for this session...</span>
          </div>
          <p className="text-xs text-muted-foreground">
            Your submitted details are already saved. You can switch to other sessions or refresh the page without losing progress.
          </p>
        </div>

        <div className="space-y-3 pt-1">
          <div className="space-y-2">
            <Skeleton className="h-3 w-16" />
            <Skeleton className="h-9 w-full rounded-lg" />
          </div>
          <div className="space-y-2.5 bg-muted/30 border border-border/60 rounded-lg p-4">
            <Skeleton className="h-3.5 w-32" />
            <Skeleton className="h-3.5 w-full" />
            <Skeleton className="h-3.5 w-11/12" />
            <Skeleton className="h-3.5 w-4/5" />
            <div className="pt-2 border-t border-border/40 space-y-1.5">
              <Skeleton className="h-3 w-28" />
              <Skeleton className="h-3 w-44" />
            </div>
          </div>
        </div>
      </div>
    );
  }

  if (email.status === "failed") {
    return (
      <div className="relative bg-card border border-destructive/30 rounded-xl shadow-sm p-6 space-y-3 overflow-hidden">
        {isRetrying && <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />}
        <div className="flex items-start gap-2.5 text-destructive">
          <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
          <div className="space-y-1 min-w-0">
            <p className="text-sm font-semibold">Email generation failed</p>
            <p className="text-xs text-muted-foreground break-words">
              {retryError || email.errorMessage || "Something went wrong while generating the email. Your submitted details are saved."}
            </p>
          </div>
        </div>
        {onRetry && (
          <div className="flex justify-end">
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={onRetry}
              disabled={isRetrying}
              className="h-8 px-3 text-xs font-semibold cursor-pointer"
            >
              {isRetrying ? (
                <>
                  <Spinner size="sm" className="mr-1.5" label="Retrying email generation" />
                  Retrying...
                </>
              ) : (
                <>
                  <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
                  Retry Generation
                </>
              )}
            </Button>
          </div>
        )}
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
          <CopyButton
            onCopy={async () => {
              await navigator.clipboard.writeText(email.subject);
            }}
            label="Copy Subject"
          />
        </div>
        <div className="rounded-lg bg-muted/35 border border-border/60 px-3.5 py-2.5">
          <p className="text-sm font-semibold text-foreground select-text break-words">
            {email.subject}
          </p>
        </div>
      </div>

      {/* Email Body Output (Formatted Preview + Rich HTML Copy with clickable hyperlinks) */}
      <div className="bg-card border border-border rounded-xl shadow-sm p-4 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
              Email Body
            </h3>
            <span className="hidden sm:inline text-[11px] text-muted-foreground/80">
              Copies with formatting &amp; clickable links
            </span>
          </div>
          <CopyButton
            onCopy={() => copyFormattedEmailToClipboard(email.body)}
            label="Copy Body"
            title="Copies formatted email with clickable hyperlinks for Gmail/Outlook"
          />
        </div>
        <div className="rounded-lg bg-background border border-border/70 px-5 py-4 shadow-xs">
          <FormattedEmailBody body={email.body} />
        </div>
      </div>
    </div>
  );
}
