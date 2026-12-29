import { AlertCircle, Sparkles } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Spinner } from "@/components/ui/spinner";
import { LoadingBar } from "@/components/LoadingState";

interface EmailComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onClear: () => void;
  isSubmitting: boolean;
  isSessionGenerating: boolean;
  error: string | null;
}

export function EmailComposer({
  value,
  onChange,
  onSubmit,
  onClear,
  isSubmitting,
  isSessionGenerating,
  error,
}: EmailComposerProps) {
  const hasInput = value.trim().length > 0;
  const busy = isSubmitting || isSessionGenerating;

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!busy) onSubmit();
      }}
      className="relative bg-card border border-border rounded-xl shadow-sm p-4 space-y-3 overflow-hidden"
    >
      {busy && <LoadingBar className="absolute top-0 left-0 right-0 rounded-none" />}
      <div className="flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-bold text-foreground">Job / Outreach Details</h2>
          <p className="text-xs text-muted-foreground">
            Paste anything here (optional) — we&apos;ll extract the company, role, recruiter name, and JD automatically.
          </p>
        </div>

        {hasInput && !isSessionGenerating && (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={onClear}
            disabled={isSubmitting}
            className="h-7 px-2.5 text-xs text-muted-foreground hover:text-foreground cursor-pointer shrink-0"
          >
            Clear
          </Button>
        )}
      </div>

      <Textarea
        value={value}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && !busy) {
            e.preventDefault();
            onSubmit();
          }
        }}
        placeholder="Paste a Job Description, recruiter message, LinkedIn post, company name, role, recruiter name, or any notes..."
        className="min-h-[190px] max-h-[380px] resize-y text-sm leading-relaxed bg-background"
        disabled={busy}
      />

      {error && (
        <div className="p-2.5 rounded-lg border border-destructive/30 bg-destructive/10 text-destructive text-xs flex items-center gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0" />
          <span className="break-words">{error}</span>
        </div>
      )}

      <div className="flex items-center justify-between gap-2 pt-0.5">
        <span className="text-[11px] text-muted-foreground tabular-nums">
          {isSessionGenerating
            ? "Session saved · You can switch sessions or click New Email"
            : hasInput
              ? `${value.trim().length.toLocaleString()} chars · Ctrl+Enter to generate`
              : "Optional · Leave empty for a general outreach email"}
        </span>

        <Button
          type="submit"
          disabled={busy}
          className="h-9 px-5 text-xs font-semibold bg-indigo-600 hover:bg-indigo-500 text-white cursor-pointer shrink-0"
        >
          {isSubmitting ? (
            <>
              <Spinner size="sm" className="mr-1.5" label="Creating session" />
              Creating Session...
            </>
          ) : isSessionGenerating ? (
            <>
              <Spinner size="sm" className="mr-1.5" label="Generating email" />
              Generating...
            </>
          ) : (
            <>
              <Sparkles className="w-3.5 h-3.5 mr-1.5" />
              Generate Email
            </>
          )}
        </Button>
      </div>
    </form>
  );
}
