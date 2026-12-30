import * as React from "react";
import { Sparkles, AlertCircle, Copy, Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

export function RawCodeEditor({
  value,
  onChange,
  language,
  readOnly = false,
  minHeight = "540px",
  placeholder,
}: {
  value: string;
  onChange?: (next: string) => void;
  language: "json" | "latex" | "markdown";
  readOnly?: boolean;
  minHeight?: string;
  placeholder?: string;
}) {
  const [copied, setCopied] = React.useState(false);

  const jsonError = React.useMemo(() => {
    if (language !== "json") return null;
    try {
      JSON.parse(value);
      return null;
    } catch (err) {
      return err instanceof Error ? err.message : "Invalid JSON";
    }
  }, [language, value]);

  const stats = React.useMemo(() => {
    const lines = value.split(/\r?\n/).length;
    const chars = value.length;
    return { lines, chars };
  }, [value]);

  const handleFormat = () => {
    if (language !== "json" || !onChange) return;
    try {
      const parsed = JSON.parse(value);
      onChange(`${JSON.stringify(parsed, null, 2)}\n`);
    } catch {
      // ignore invalid JSON
    }
  };

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    } catch {
      // ignore clipboard errors
    }
  };

  return (
    <div className="rounded-xl border border-border/70 bg-card overflow-hidden">
      <div className="px-3 py-2 border-b border-border/50 bg-muted/30 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-[11px] text-muted-foreground font-mono">
          <span className="uppercase font-semibold text-foreground/80">{language}</span>
          <span>•</span>
          <span>{stats.lines.toLocaleString()} lines</span>
          <span>•</span>
          <span>{stats.chars.toLocaleString()} chars</span>
        </div>
        <div className="flex items-center gap-1.5">
          {language === "json" && !readOnly && (
            <Button
              type="button"
              size="xs"
              variant="outline"
              disabled={Boolean(jsonError)}
              onClick={handleFormat}
            >
              <Sparkles className="w-3 h-3 mr-1" />
              Format JSON
            </Button>
          )}
          <Button type="button" size="xs" variant="ghost" onClick={() => void handleCopy()}>
            {copied ? (
              <>
                <Check className="w-3 h-3 mr-1 text-emerald-500" />
                Copied
              </>
            ) : (
              <>
                <Copy className="w-3 h-3 mr-1" />
                Copy
              </>
            )}
          </Button>
        </div>
      </div>

      {jsonError && (
        <div className="px-3 py-2 bg-destructive/10 border-b border-destructive/30 text-destructive text-xs flex items-start gap-2">
          <AlertCircle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <span className="font-mono break-all">JSON syntax error: {jsonError}</span>
        </div>
      )}

      <Textarea
        value={value}
        readOnly={readOnly}
        onChange={(e) => onChange?.(e.target.value)}
        placeholder={placeholder}
        spellCheck={false}
        style={{ minHeight }}
        className={cn(
          "border-0 rounded-none font-mono text-xs leading-relaxed resize-y focus-visible:ring-0 bg-background/70 p-3.5",
          readOnly && "opacity-90"
        )}
      />
    </div>
  );
}
