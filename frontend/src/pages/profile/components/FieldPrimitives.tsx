import * as React from "react";
import { Plus, Trash2, X, CalendarCheck2, Save, RotateCcw, Code2, FormInput, CheckCircle2, AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { cn } from "@/lib/utils";

export interface SelectOption {
  value: string;
  label: string;
}

export function ShadcnSelect({
  value,
  onValueChange,
  options,
  placeholder = "Select...",
  size = "default",
  disabled = false,
  className,
  contentClassName,
  ariaLabel,
  id,
}: {
  value: string;
  onValueChange: (value: string) => void;
  options: readonly (string | SelectOption)[];
  placeholder?: string;
  size?: "sm" | "default";
  disabled?: boolean;
  className?: string;
  contentClassName?: string;
  ariaLabel?: string;
  id?: string;
}) {
  const normalized: SelectOption[] = React.useMemo(
    () => options.map((opt) => (typeof opt === "string" ? { value: opt, label: opt } : opt)),
    [options]
  );
  const selected = normalized.find((opt) => opt.value === value);

  return (
    <Select
      value={value}
      onValueChange={(next) => {
        if (next !== null) onValueChange(next);
      }}
      disabled={disabled}
      modal={false}
    >
      <SelectTrigger
        id={id}
        size={size}
        aria-label={ariaLabel}
        className={cn("bg-background", className)}
      >
        <SelectValue>{() => selected?.label ?? (value || placeholder)}</SelectValue>
      </SelectTrigger>
      <SelectContent align="start" className={contentClassName}>
        {normalized.map((opt) => (
          <SelectItem key={opt.value} value={opt.value}>
            {opt.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export interface ProvenanceMeta {
  id: string;
  status: "verified" | "unverified" | "draft" | "deprecated";
  last_verified: string;
  source: string;
}

export function SectionCard({
  title,
  description,
  actions,
  badge,
  children,
  className,
}: {
  title: string;
  description?: string;
  actions?: React.ReactNode;
  badge?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("rounded-xl border border-border/70 bg-card shadow-xs overflow-hidden", className)}>
      <div className="px-4 py-3 border-b border-border/50 bg-muted/20 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <h3 className="text-sm font-bold text-foreground">{title}</h3>
            {badge}
          </div>
          {description && <p className="text-xs text-muted-foreground mt-0.5">{description}</p>}
        </div>
        {actions && <div className="flex items-center gap-1.5 flex-wrap">{actions}</div>}
      </div>
      <div className="p-4 space-y-4">{children}</div>
    </div>
  );
}

export function FormField({
  label,
  hint,
  required,
  children,
  className,
}: {
  label: string;
  hint?: string;
  required?: boolean;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={cn("space-y-1.5 min-w-0", className)}>
      <div className="flex items-center justify-between gap-2">
        <label className="text-xs font-semibold text-foreground/90">
          {label}
          {required && <span className="text-destructive ml-0.5">*</span>}
        </label>
        {hint && <span className="text-[11px] text-muted-foreground truncate">{hint}</span>}
      </div>
      {children}
    </div>
  );
}

export function ToggleRow({
  label,
  description,
  checked,
  onChange,
  nullable = false,
  className,
}: {
  label: string;
  description?: string;
  checked: boolean | null | undefined;
  onChange: (value: boolean | null) => void;
  nullable?: boolean;
  className?: string;
}) {
  if (nullable) {
    return (
      <div
        className={cn(
          "flex items-center justify-between gap-3 rounded-lg border border-border/60 bg-background/60 px-3 py-2",
          className
        )}
      >
        <div className="min-w-0">
          <div className="text-xs font-medium text-foreground">{label}</div>
          {description && <div className="text-[11px] text-muted-foreground">{description}</div>}
        </div>
        <ShadcnSelect
          size="sm"
          value={checked === true ? "true" : checked === false ? "false" : "null"}
          onValueChange={(v) => onChange(v === "true" ? true : v === "false" ? false : null)}
          options={[
            { value: "true", label: "Yes (true)" },
            { value: "false", label: "No (false)" },
            { value: "null", label: "Unset (null)" },
          ]}
          className="min-w-[116px]"
          ariaLabel={label}
        />
      </div>
    );
  }

  return (
    <label
      className={cn(
        "flex items-center justify-between gap-3 rounded-lg border border-border/60 bg-background/60 px-3 py-2 cursor-pointer hover:bg-muted/30 transition-colors",
        className
      )}
    >
      <div className="min-w-0">
        <div className="text-xs font-medium text-foreground">{label}</div>
        {description && <div className="text-[11px] text-muted-foreground">{description}</div>}
      </div>
      <input
        type="checkbox"
        checked={Boolean(checked)}
        onChange={(e) => onChange(e.target.checked)}
        className="h-4 w-4 accent-indigo-600 rounded cursor-pointer shrink-0"
      />
    </label>
  );
}

export function TagListEditor({
  values,
  onChange,
  placeholder = "Add item and press Enter",
  emptyText = "No items added.",
  allowDuplicates = false,
  className,
}: {
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  emptyText?: string;
  allowDuplicates?: boolean;
  className?: string;
}) {
  const [draft, setDraft] = React.useState("");

  const addDraft = () => {
    const parts = draft
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
    if (parts.length === 0) return;
    if (allowDuplicates) {
      onChange([...values, ...parts]);
    } else {
      const existing = new Set(values);
      const next = [...values];
      for (const p of parts) {
        if (!existing.has(p)) {
          existing.add(p);
          next.push(p);
        }
      }
      onChange(next);
    }
    setDraft("");
  };

  return (
    <div className={cn("space-y-2", className)}>
      <div className="flex gap-1.5">
        <Input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              addDraft();
            }
          }}
          placeholder={placeholder}
          className="h-8 text-xs"
        />
        <Button type="button" size="sm" variant="outline" onClick={addDraft} className="h-8 px-2.5 text-xs">
          <Plus className="w-3.5 h-3.5 mr-1" />
          Add
        </Button>
      </div>
      {values.length === 0 ? (
        <p className="text-[11px] text-muted-foreground italic">{emptyText}</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {values.map((val, idx) => (
            <Badge
              key={`${val}-${idx}`}
              variant="secondary"
              className="gap-1 pr-1 text-[11px] font-normal max-w-full"
            >
              <span className="truncate max-w-[260px]" title={val}>
                {val}
              </span>
              <button
                type="button"
                onClick={() => onChange(values.filter((_, i) => i !== idx))}
                className="rounded-full hover:bg-foreground/15 p-0.5 cursor-pointer"
                aria-label={`Remove ${val}`}
              >
                <X className="w-3 h-3" />
              </button>
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}

export function StringMapOfListsEditor({
  map,
  onChange,
  keyLabel = "Key",
  valuePlaceholder = "Add value (comma-separated allowed)",
  searchable = false,
}: {
  map: Record<string, string[]>;
  onChange: (next: Record<string, string[]>) => void;
  keyLabel?: string;
  valuePlaceholder?: string;
  searchable?: boolean;
}) {
  const [newKey, setNewKey] = React.useState("");
  const [search, setSearch] = React.useState("");

  const keys = Object.keys(map ?? {}).filter((k) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return k.toLowerCase().includes(q) || (map[k] ?? []).some((v) => v.toLowerCase().includes(q));
  });

  const addKey = () => {
    const k = newKey.trim();
    if (!k || k in map) return;
    onChange({ ...map, [k]: [] });
    setNewKey("");
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {searchable && (
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={`Search ${keyLabel.toLowerCase()}s or values...`}
            className="h-8 text-xs flex-1 min-w-[180px]"
          />
        )}
        <div className="flex gap-1.5 flex-1 min-w-[220px]">
          <Input
            value={newKey}
            onChange={(e) => setNewKey(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                addKey();
              }
            }}
            placeholder={`New ${keyLabel.toLowerCase()}...`}
            className="h-8 text-xs"
          />
          <Button type="button" size="sm" variant="outline" onClick={addKey} className="h-8 text-xs">
            <Plus className="w-3.5 h-3.5 mr-1" />
            Add {keyLabel}
          </Button>
        </div>
      </div>

      <div className="space-y-2 max-h-[520px] overflow-y-auto pr-1 custom-scrollbar">
        {keys.length === 0 ? (
          <p className="text-xs text-muted-foreground italic py-4 text-center">No entries matching filter.</p>
        ) : (
          keys.map((k) => (
            <div key={k} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold font-mono text-foreground">{k}</span>
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  className="text-destructive hover:bg-destructive/10"
                  onClick={() => {
                    const next = { ...map };
                    delete next[k];
                    onChange(next);
                  }}
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </Button>
              </div>
              <TagListEditor
                values={map[k] ?? []}
                onChange={(nextList) => onChange({ ...map, [k]: nextList })}
                placeholder={valuePlaceholder}
              />
            </div>
          ))
        )}
      </div>
    </div>
  );
}

export function DynamicObjectEditor({
  value,
  onChange,
  depth = 0,
}: {
  value: Record<string, unknown>;
  onChange: (next: Record<string, unknown>) => void;
  depth?: number;
}) {
  const [newKey, setNewKey] = React.useState("");
  const entries = Object.entries(value ?? {});

  return (
    <div className={cn("space-y-2", depth > 0 && "pl-3 border-l border-border/60")}>
      {entries.map(([k, v]) => (
        <div key={k} className="rounded-lg border border-border/50 bg-background/50 p-2.5 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-semibold font-mono text-foreground/90">{k}</span>
            <button
              type="button"
              onClick={() => {
                const next = { ...value };
                delete next[k];
                onChange(next);
              }}
              className="text-muted-foreground hover:text-destructive cursor-pointer"
              title={`Delete ${k}`}
            >
              <Trash2 className="w-3 h-3" />
            </button>
          </div>
          {typeof v === "boolean" ? (
            <label className="flex items-center gap-2 text-xs cursor-pointer">
              <input
                type="checkbox"
                checked={v}
                onChange={(e) => onChange({ ...value, [k]: e.target.checked })}
                className="accent-indigo-600"
              />
              {v ? "true" : "false"}
            </label>
          ) : typeof v === "number" ? (
            <Input
              type="number"
              step="any"
              value={String(v)}
              onChange={(e) => onChange({ ...value, [k]: e.target.value === "" ? 0 : Number(e.target.value) })}
              className="h-8 text-xs font-mono"
            />
          ) : typeof v === "string" ? (
            v.length > 90 || v.includes("\n") ? (
              <Textarea
                value={v}
                onChange={(e) => onChange({ ...value, [k]: e.target.value })}
                className="text-xs font-mono min-h-[60px]"
              />
            ) : (
              <Input
                value={v}
                onChange={(e) => onChange({ ...value, [k]: e.target.value })}
                className="h-8 text-xs font-mono"
              />
            )
          ) : Array.isArray(v) && v.every((item) => typeof item === "string") ? (
            <TagListEditor
              values={v as string[]}
              onChange={(nextArr) => onChange({ ...value, [k]: nextArr })}
            />
          ) : v && typeof v === "object" && !Array.isArray(v) ? (
            <DynamicObjectEditor
              value={v as Record<string, unknown>}
              onChange={(nextObj) => onChange({ ...value, [k]: nextObj })}
              depth={depth + 1}
            />
          ) : (
            <Textarea
              value={JSON.stringify(v, null, 2)}
              onChange={(e) => {
                try {
                  const parsed = JSON.parse(e.target.value);
                  onChange({ ...value, [k]: parsed });
                } catch {
                  // Ignore invalid intermediate JSON while editing
                }
              }}
              className="text-xs font-mono min-h-[70px]"
            />
          )}
        </div>
      ))}
      <div className="flex gap-1.5 pt-1">
        <Input
          value={newKey}
          onChange={(e) => setNewKey(e.target.value)}
          placeholder="Add field key..."
          className="h-7 text-xs font-mono"
        />
        <Button
          type="button"
          size="xs"
          variant="outline"
          onClick={() => {
            const k = newKey.trim();
            if (!k || k in value) return;
            onChange({ ...value, [k]: "" });
            setNewKey("");
          }}
        >
          <Plus className="w-3 h-3 mr-1" />
          Add
        </Button>
      </div>
    </div>
  );
}

export function MetaEditor({
  meta,
  onChange,
}: {
  meta: ProvenanceMeta;
  onChange: (next: ProvenanceMeta) => void;
}) {
  const today = new Date().toISOString().slice(0, 10);
  return (
    <SectionCard
      title="Provenance Metadata"
      description="Verification tracking used for profile health and staleness checks."
      actions={
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-7 text-xs"
          onClick={() => onChange({ ...meta, last_verified: today })}
        >
          <CalendarCheck2 className="w-3.5 h-3.5 mr-1" />
          Stamp Today ({today})
        </Button>
      }
    >
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-3">
        <FormField label="ID">
          <Input
            value={meta.id ?? ""}
            onChange={(e) => onChange({ ...meta, id: e.target.value })}
            className="h-8 text-xs font-mono"
          />
        </FormField>
        <FormField label="Status">
          <ShadcnSelect
            value={meta.status ?? "verified"}
            onValueChange={(v) =>
              onChange({ ...meta, status: v as ProvenanceMeta["status"] })
            }
            options={["verified", "unverified", "draft", "deprecated"]}
            className="w-full"
            ariaLabel="Status"
          />
        </FormField>
        <FormField label="Last Verified (YYYY-MM-DD)">
          <Input
            type="date"
            value={meta.last_verified ?? ""}
            onChange={(e) => onChange({ ...meta, last_verified: e.target.value })}
            className="h-8 text-xs font-mono"
          />
        </FormField>
        <FormField label="Source">
          <Input
            value={meta.source ?? ""}
            onChange={(e) => onChange({ ...meta, source: e.target.value })}
            className="h-8 text-xs"
          />
        </FormField>
      </div>
    </SectionCard>
  );
}

export function EditorActionBar({
  filePath,
  dirty,
  isSaving,
  writable = true,
  mode,
  onModeChange,
  onSave,
  onRevert,
  saveStatus,
  extraActions,
  showModeToggle = true,
}: {
  filePath: string;
  dirty: boolean;
  isSaving: boolean;
  writable?: boolean;
  mode: "form" | "raw";
  onModeChange: (mode: "form" | "raw") => void;
  onSave: () => void;
  onRevert: () => void;
  saveStatus: { type: "success" | "error"; message: string } | null;
  extraActions?: React.ReactNode;
  showModeToggle?: boolean;
}) {
  return (
    <div className="sticky top-0 z-20 rounded-xl border border-border/70 bg-background/95 backdrop-blur-md px-3.5 py-2.5 shadow-sm flex flex-wrap items-center justify-between gap-2">
      <div className="flex items-center gap-2 min-w-0 flex-wrap">
        <code className="text-[11px] font-mono px-2 py-0.5 rounded bg-muted text-foreground/85 truncate max-w-[320px]">
          profile/{filePath}
        </code>
        {!writable && (
          <Badge variant="outline" className="text-[10px]">
            Read-only
          </Badge>
        )}
        {dirty && writable && (
          <Badge className="bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30 text-[10px]">
            Unsaved changes
          </Badge>
        )}
        {saveStatus && (
          <span
            className={cn(
              "inline-flex items-center gap-1 text-[11px] font-medium",
              saveStatus.type === "success"
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-destructive"
            )}
          >
            {saveStatus.type === "success" ? (
              <CheckCircle2 className="w-3.5 h-3.5" />
            ) : (
              <AlertCircle className="w-3.5 h-3.5" />
            )}
            <span className="truncate max-w-[280px]" title={saveStatus.message}>
              {saveStatus.message}
            </span>
          </span>
        )}
      </div>

      <div className="flex items-center gap-1.5 flex-wrap">
        {extraActions}
        {showModeToggle && (
          <div className="inline-flex rounded-lg border border-border/60 p-0.5 bg-muted/40">
            <button
              type="button"
              onClick={() => onModeChange("form")}
              className={cn(
                "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                mode === "form"
                  ? "bg-background text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <FormInput className="w-3 h-3" />
              Form
            </button>
            <button
              type="button"
              onClick={() => onModeChange("raw")}
              className={cn(
                "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                mode === "raw"
                  ? "bg-background text-foreground shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Code2 className="w-3 h-3" />
              Raw JSON
            </button>
          </div>
        )}
        {writable && (
          <>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={!dirty || isSaving}
              onClick={onRevert}
              className="h-7 text-xs"
            >
              <RotateCcw className="w-3.5 h-3.5 mr-1" />
              Revert
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!dirty || isSaving}
              onClick={onSave}
              className="h-7 text-xs bg-indigo-600 hover:bg-indigo-700 text-white"
            >
              {isSaving ? (
                <>
                  <Spinner size="sm" className="mr-1.5" />
                  Saving...
                </>
              ) : (
                <>
                  <Save className="w-3.5 h-3.5 mr-1" />
                  Save Changes
                </>
              )}
            </Button>
          </>
        )}
      </div>
    </div>
  );
}
