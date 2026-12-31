import * as React from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

interface AccordionContextValue {
  openId: string | null;
  toggle: (id: string) => void;
}

const AccordionContext = React.createContext<AccordionContextValue | null>(null);

/**
 * Single-open accordion group.
 * All sections start collapsed by default (defaultOpenId = null).
 * Opening one section automatically collapses the previously open section.
 */
export function AccordionGroup({
  defaultOpenId = null,
  value,
  onValueChange,
  className,
  children,
}: {
  defaultOpenId?: string | null;
  value?: string | null;
  onValueChange?: (next: string | null) => void;
  className?: string;
  children: React.ReactNode;
}) {
  const [internalOpen, setInternalOpen] = React.useState<string | null>(defaultOpenId);
  const isControlled = value !== undefined;
  const openId = isControlled ? value : internalOpen;

  const toggle = React.useCallback(
    (id: string) => {
      const next = openId === id ? null : id;
      if (!isControlled) setInternalOpen(next);
      onValueChange?.(next);
    },
    [isControlled, onValueChange, openId]
  );

  const ctx = React.useMemo(() => ({ openId, toggle }), [openId, toggle]);

  return (
    <AccordionContext.Provider value={ctx}>
      <div className={cn("space-y-2.5", className)}>{children}</div>
    </AccordionContext.Provider>
  );
}

export function AccordionItem({
  id,
  title,
  description,
  icon: Icon,
  badge,
  actions,
  children,
  className,
  nested = false,
}: {
  id: string;
  title: React.ReactNode;
  description?: React.ReactNode;
  icon?: React.ComponentType<{ className?: string }>;
  badge?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  nested?: boolean;
}) {
  const ctx = React.useContext(AccordionContext);
  const [localOpen, setLocalOpen] = React.useState(false);

  const isOpen = ctx ? ctx.openId === id : localOpen;
  const handleToggle = () => {
    if (ctx) ctx.toggle(id);
    else setLocalOpen((prev) => !prev);
  };

  return (
    <div
      className={cn(
        "rounded-xl border transition-colors overflow-hidden",
        nested
          ? isOpen
            ? "border-indigo-500/35 bg-card shadow-xs"
            : "border-border/60 bg-background/70 hover:border-border"
          : isOpen
            ? "border-indigo-500/35 bg-card shadow-sm"
            : "border-border/70 bg-card shadow-xs hover:border-border",
        className
      )}
    >
      <div
        className={cn(
          "flex items-center justify-between gap-2 transition-colors",
          nested ? "px-3.5 py-2.5" : "px-4 py-3.5",
          isOpen ? "bg-indigo-500/[0.04] border-b border-border/50" : "hover:bg-muted/30"
        )}
      >
        <button
          type="button"
          onClick={handleToggle}
          aria-expanded={isOpen}
          className="flex items-start gap-3 min-w-0 flex-1 text-left cursor-pointer"
        >
          {Icon && (
            <div
              className={cn(
                "rounded-lg flex items-center justify-center shrink-0 mt-0.5 transition-colors",
                nested ? "w-6 h-6" : "w-8 h-8",
                isOpen
                  ? "bg-indigo-500/15 text-indigo-600 dark:text-indigo-400"
                  : "bg-muted text-muted-foreground"
              )}
            >
              <Icon className={nested ? "w-3.5 h-3.5" : "w-4 h-4"} />
            </div>
          )}
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2 flex-wrap">
              <span className={cn("font-semibold text-foreground", nested ? "text-xs" : "text-sm")}>
                {title}
              </span>
              {badge}
            </div>
            {description && (
              <div className={cn("text-muted-foreground mt-0.5 break-words", nested ? "text-[11px]" : "text-xs")}>
                {description}
              </div>
            )}
          </div>
        </button>

        <div className="flex items-center gap-1.5 shrink-0">
          {actions}
          <button
            type="button"
            onClick={handleToggle}
            aria-label={isOpen ? "Collapse section" : "Expand section"}
            className="p-1 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted/60 cursor-pointer transition-colors"
          >
            <ChevronDown
              className={cn(
                "w-4 h-4 transition-transform duration-200",
                isOpen && "rotate-180 text-indigo-600 dark:text-indigo-400"
              )}
            />
          </button>
        </div>
      </div>

      {isOpen && (
        <div className={cn(nested ? "p-3.5 space-y-3" : "p-4 space-y-4")}>{children}</div>
      )}
    </div>
  );
}
