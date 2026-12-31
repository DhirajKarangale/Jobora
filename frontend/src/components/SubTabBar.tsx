import * as React from "react";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export interface SubTabOption<T extends string = string> {
  id: T;
  label: string;
  description?: string;
  icon?: React.ComponentType<{ className?: string }>;
  badge?: string | number | null;
}

export function SubTabBar<T extends string>({
  tabs,
  value,
  onChange,
  className,
}: {
  tabs: readonly SubTabOption<T>[];
  value: T;
  onChange: (next: T) => void;
  className?: string;
}) {
  const activeMeta = tabs.find((t) => t.id === value) ?? tabs[0];
  return (
    <div className={cn("rounded-xl border border-border/70 bg-card p-3 shadow-xs space-y-2", className)}>
      <div className="flex flex-wrap gap-1.5">
        {tabs.map((tab) => {
          const active = tab.id === value;
          const Icon = tab.icon;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => onChange(tab.id)}
              className={cn(
                "inline-flex items-center gap-1.5 px-3 py-2 rounded-lg text-xs font-semibold border transition-colors cursor-pointer",
                active
                  ? "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border-indigo-500/35 shadow-xs"
                  : "bg-background/70 text-muted-foreground border-border/60 hover:bg-muted/50 hover:text-foreground"
              )}
            >
              {Icon && (
                <Icon
                  className={cn(
                    "w-3.5 h-3.5 shrink-0",
                    active ? "text-indigo-600 dark:text-indigo-400" : "text-muted-foreground"
                  )}
                />
              )}
              <span>{tab.label}</span>
              {tab.badge !== undefined && tab.badge !== null && (
                <Badge
                  variant={active ? "secondary" : "outline"}
                  className="text-[10px] px-1.5 py-0 h-4 font-mono"
                >
                  {tab.badge}
                </Badge>
              )}
            </button>
          );
        })}
      </div>
      {activeMeta?.description && (
        <p className="text-xs text-muted-foreground px-1">{activeMeta.description}</p>
      )}
    </div>
  );
}
