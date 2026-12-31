import * as React from "react";
import {
  AlertCircle,
  CalendarCheck2,
  Check,
  CheckCircle2,
  Code2,
  Eye,
  EyeOff,
  FormInput,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  Trash2,
  X,
} from "lucide-react";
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
import { AccordionItem } from "./AccordionGroup";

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
  const optionsKey = options
    .map((opt) => (typeof opt === "string" ? `s:${opt}` : `o:${opt.value}\0${opt.label}`))
    .join("\x01");
  const normalized: SelectOption[] = React.useMemo(
    () =>
      optionsKey
        ? optionsKey.split("\x01").map((entry) => {
            if (entry.startsWith("s:")) {
              const v = entry.slice(2);
              return { value: v, label: v };
            }
            const sep = entry.indexOf("\0");
            return { value: entry.slice(2, sep), label: entry.slice(sep + 1) };
          })
        : [],
    [optionsKey]
  );
  const selected = normalized.find((opt) => opt.value === value);
  const displayText = selected?.label ?? (value || placeholder);

  return (
    <Select
      value={value}
      onValueChange={(next) => {
        if (next !== null && next !== value) onValueChange(next);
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
        <SelectValue placeholder={placeholder}>{displayText}</SelectValue>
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
      <div className="px-4 py-3 border-b border-border/50 bg-muted/20 flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h3 className="text-sm font-bold text-foreground">{title}</h3>
            {badge}
          </div>
          {description && (
            <p className="text-xs text-muted-foreground mt-0.5 break-words">{description}</p>
          )}
        </div>
        {actions && <div className="flex items-center gap-1.5 flex-wrap shrink-0">{actions}</div>}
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
      <div className="flex flex-wrap items-baseline justify-between gap-x-2 gap-y-0.5">
        <label className="text-xs font-semibold text-foreground/90">
          {label}
          {required && <span className="text-destructive ml-0.5">*</span>}
        </label>
        {hint && (
          <span className="text-[11px] text-muted-foreground break-words">{hint}</span>
        )}
      </div>
      {children}
    </div>
  );
}

/**
 * Password-style masked input with an eye icon embedded inside the right side of the container.
 * Used for salary and notice period fields in Private Information.
 */
export function SensitiveInput({
  value,
  onChange,
  inputType = "text",
  revealed,
  onToggleReveal,
  placeholder = "Not set",
  className,
  ariaLabel,
  min,
  max,
  step,
  mono = false,
  disabled = false,
}: {
  value: string | number | null | undefined;
  onChange: (rawValue: string) => void;
  inputType?: "text" | "number" | "date" | "email" | "tel";
  revealed: boolean;
  onToggleReveal: () => void;
  placeholder?: string;
  className?: string;
  ariaLabel?: string;
  min?: number;
  max?: number;
  step?: string | number;
  mono?: boolean;
  disabled?: boolean;
}) {
  const stringVal = value === null || value === undefined ? "" : String(value);

  return (
    <div className={cn("relative flex items-center", className)}>
      <Input
        type={revealed ? inputType : "password"}
        value={stringVal}
        min={revealed ? min : undefined}
        max={revealed ? max : undefined}
        step={revealed ? step : undefined}
        disabled={disabled}
        readOnly={!revealed && !disabled}
        placeholder={placeholder}
        aria-label={ariaLabel}
        autoComplete="off"
        onChange={(e) => {
          if (revealed && !disabled) onChange(e.target.value);
        }}
        className={cn(
          "h-9 text-xs pr-10 flex-1 min-w-0",
          mono && "font-mono",
          !revealed && "tracking-[0.2em] cursor-default select-none",
          !revealed && !disabled && "bg-muted/30"
        )}
      />
      <button
        type="button"
        onClick={onToggleReveal}
        title={revealed ? "Hide value" : "Show value"}
        aria-label={revealed ? `Hide ${ariaLabel || "value"}` : `Show ${ariaLabel || "value"}`}
        className="absolute right-1.5 inline-flex items-center justify-center h-7 w-7 rounded-md text-muted-foreground hover:text-foreground hover:bg-muted/70 transition-colors cursor-pointer"
      >
        {revealed ? (
          <EyeOff className="w-4 h-4" />
        ) : (
          <Eye className="w-4 h-4 text-indigo-600 dark:text-indigo-400" />
        )}
      </button>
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
          <div className="text-xs font-medium text-foreground break-words">{label}</div>
          {description && (
            <div className="text-[11px] text-muted-foreground break-words">{description}</div>
          )}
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
          className="min-w-[116px] shrink-0"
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
        <div className="text-xs font-medium text-foreground break-words">{label}</div>
        {description && (
          <div className="text-[11px] text-muted-foreground break-words">{description}</div>
        )}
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
  splitOnComma = true,
  className,
}: {
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  emptyText?: string;
  allowDuplicates?: boolean;
  splitOnComma?: boolean;
  className?: string;
}) {
  const [draft, setDraft] = React.useState("");
  const [editingIdx, setEditingIdx] = React.useState<number | null>(null);
  const [editDraft, setEditDraft] = React.useState("");

  const addDraft = () => {
    const parts = splitOnComma
      ? draft
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean)
      : [draft.trim()].filter(Boolean);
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

  const commitEdit = () => {
    if (editingIdx === null) return;
    const trimmed = editDraft.trim();
    if (!trimmed) {
      onChange(values.filter((_, i) => i !== editingIdx));
    } else {
      const next = [...values];
      next[editingIdx] = trimmed;
      onChange(next);
    }
    setEditingIdx(null);
    setEditDraft("");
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
        <Button type="button" size="sm" variant="outline" onClick={addDraft} className="h-8 px-2.5 text-xs shrink-0">
          <Plus className="w-3.5 h-3.5 mr-1" />
          Add
        </Button>
      </div>
      {values.length === 0 ? (
        <p className="text-[11px] text-muted-foreground italic">{emptyText}</p>
      ) : (
        <div className="flex flex-wrap gap-1.5">
          {values.map((val, idx) =>
            editingIdx === idx ? (
              <div key={`edit-${idx}`} className="flex items-center gap-1 rounded-md border border-indigo-500/50 bg-background px-1.5 py-0.5 max-w-full">
                <Input
                  value={editDraft}
                  autoFocus
                  onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      e.preventDefault();
                      commitEdit();
                    } else if (e.key === "Escape") {
                      setEditingIdx(null);
                    }
                  }}
                  className="h-6 text-[11px] min-w-[140px] border-0 px-1 focus-visible:ring-0"
                />
                <button
                  type="button"
                  onClick={commitEdit}
                  className="text-emerald-600 hover:bg-emerald-500/10 rounded p-0.5 cursor-pointer"
                  aria-label="Save item"
                >
                  <Check className="w-3 h-3" />
                </button>
                <button
                  type="button"
                  onClick={() => setEditingIdx(null)}
                  className="text-muted-foreground hover:bg-muted rounded p-0.5 cursor-pointer"
                  aria-label="Cancel edit"
                >
                  <X className="w-3 h-3" />
                </button>
              </div>
            ) : (
              <Badge
                key={`${val}-${idx}`}
                variant="secondary"
                className="gap-1 pr-1 py-1 text-[11px] font-normal max-w-full h-auto whitespace-normal break-words items-start"
              >
                <span className="leading-snug break-words">{val}</span>
                <button
                  type="button"
                  onClick={() => {
                    setEditingIdx(idx);
                    setEditDraft(val);
                  }}
                  className="rounded-full hover:bg-foreground/15 p-0.5 cursor-pointer shrink-0 opacity-60 hover:opacity-100"
                  aria-label={`Edit ${val}`}
                  title="Edit item"
                >
                  <Pencil className="w-2.5 h-2.5" />
                </button>
                <button
                  type="button"
                  onClick={() => onChange(values.filter((_, i) => i !== idx))}
                  className="rounded-full hover:bg-foreground/15 p-0.5 cursor-pointer shrink-0 opacity-70 hover:opacity-100"
                  aria-label={`Remove ${val}`}
                  title="Remove item"
                >
                  <X className="w-3 h-3" />
                </button>
              </Badge>
            )
          )}
        </div>
      )}
    </div>
  );
}

/**
 * Multi-line list editor for long sentences/highlights so every character is easy to read and edit.
 */
export function LongTextListEditor({
  values,
  onChange,
  placeholder = "Enter text...",
  addLabel = "Add Item",
  emptyText = "No items added.",
}: {
  values: string[];
  onChange: (next: string[]) => void;
  placeholder?: string;
  addLabel?: string;
  emptyText?: string;
}) {
  return (
    <div className="space-y-2">
      {values.length === 0 && (
        <p className="text-[11px] text-muted-foreground italic">{emptyText}</p>
      )}
      {values.map((val, idx) => (
        <div key={idx} className="flex items-start gap-2">
          <span className="text-[10px] font-mono text-muted-foreground pt-2 w-5 text-right shrink-0">
            {idx + 1}.
          </span>
          <Textarea
            value={val}
            onChange={(e) => {
              const next = [...values];
              next[idx] = e.target.value;
              onChange(next);
            }}
            placeholder={placeholder}
            className="text-xs min-h-[52px] flex-1 leading-relaxed"
          />
          <Button
            type="button"
            size="icon-xs"
            variant="ghost"
            className="text-destructive mt-1 shrink-0"
            onClick={() => onChange(values.filter((_, i) => i !== idx))}
            title="Remove item"
          >
            <Trash2 className="w-3.5 h-3.5" />
          </Button>
        </div>
      ))}
      <Button
        type="button"
        size="xs"
        variant="outline"
        onClick={() => onChange([...values, ""])}
      >
        <Plus className="w-3 h-3 mr-1" />
        {addLabel}
      </Button>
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
          <Button type="button" size="sm" variant="outline" onClick={addKey} className="h-8 text-xs shrink-0">
            <Plus className="w-3.5 h-3.5 mr-1" />
            Add {keyLabel}
          </Button>
        </div>
      </div>

      <div className="space-y-2">
        {keys.length === 0 ? (
          <p className="text-xs text-muted-foreground italic py-4 text-center">No entries matching filter.</p>
        ) : (
          keys.map((k) => (
            <div key={k} className="rounded-lg border border-border/60 bg-background/60 p-3 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold font-mono text-foreground break-all">{k}</span>
                <Button
                  type="button"
                  size="icon-xs"
                  variant="ghost"
                  className="text-destructive hover:bg-destructive/10 shrink-0"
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

function JsonFallbackTextarea({
  value,
  onCommit,
}: {
  value: unknown;
  onCommit: (next: unknown) => void;
}) {
  const serialized = React.useMemo(() => JSON.stringify(value, null, 2) ?? "", [value]);
  const [draft, setDraft] = React.useState(serialized);
  const [error, setError] = React.useState<string | null>(null);
  const lastCommittedRef = React.useRef(serialized);

  React.useEffect(() => {
    if (serialized !== lastCommittedRef.current) {
      lastCommittedRef.current = serialized;
      setDraft(serialized);
      setError(null);
    }
  }, [serialized]);

  return (
    <div className="space-y-1">
      <Textarea
        value={draft}
        onChange={(e) => {
          const next = e.target.value;
          setDraft(next);
          try {
            const parsed = JSON.parse(next);
            const canonical = JSON.stringify(parsed, null, 2) ?? "";
            lastCommittedRef.current = canonical;
            setError(null);
            onCommit(parsed);
          } catch (err) {
            setError(err instanceof Error ? err.message : "Invalid JSON");
          }
        }}
        className="text-xs font-mono min-h-[70px]"
      />
      {error && (
        <p className="text-[11px] text-destructive flex items-center gap-1">
          <AlertCircle className="w-3 h-3 shrink-0" />
          Invalid JSON (not applied): {error}
        </p>
      )}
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
  const [newType, setNewType] = React.useState<"string" | "number" | "boolean" | "list" | "object" | "null">("string");
  const entries = Object.entries(value ?? {});

  const defaultForType = (t: typeof newType): unknown => {
    switch (t) {
      case "number":
        return 0;
      case "boolean":
        return false;
      case "list":
        return [];
      case "object":
        return {};
      case "null":
        return null;
      default:
        return "";
    }
  };

  const humanizeKey = (key: string) =>
    key
      .replace(/[_-]+/g, " ")
      .replace(/\b\w/g, (ch) => ch.toUpperCase());

  return (
    <div className={cn("space-y-2.5", depth > 0 && "pl-3.5 border-l-2 border-border/50")}>
      {entries.length === 0 && (
        <p className="text-[11px] text-muted-foreground italic">No fields configured.</p>
      )}
      {entries.map(([k, v]) => (
        <div key={k} className="rounded-lg border border-border/50 bg-background/60 p-3 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 min-w-0">
              <span className="text-xs font-semibold text-foreground">{humanizeKey(k)}</span>
              <span className="text-[10px] font-mono text-muted-foreground/80">{k}</span>
            </div>
            <button
              type="button"
              onClick={() => {
                const next = { ...value };
                delete next[k];
                onChange(next);
              }}
              className="text-muted-foreground hover:text-destructive cursor-pointer shrink-0 p-0.5 rounded hover:bg-destructive/10"
              title={`Delete ${k}`}
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          </div>
          {v === null ? (
            <div className="flex items-center gap-2 flex-wrap">
              <span className="text-xs italic text-muted-foreground">null</span>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => onChange({ ...value, [k]: "" })}
              >
                Set Text
              </Button>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => onChange({ ...value, [k]: 0 })}
              >
                Set Number
              </Button>
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => onChange({ ...value, [k]: false })}
              >
                Set Boolean
              </Button>
            </div>
          ) : typeof v === "boolean" ? (
            <label className="flex items-center gap-2 text-xs cursor-pointer">
              <input
                type="checkbox"
                checked={v}
                onChange={(e) => onChange({ ...value, [k]: e.target.checked })}
                className="accent-indigo-600 h-4 w-4"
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
          ) : Array.isArray(v) && v.every((item) => item && typeof item === "object" && !Array.isArray(item)) ? (
            <div className="space-y-2 pl-2 border-l border-border/50">
              {(v as Record<string, unknown>[]).map((item, idx) => (
                <div key={idx} className="rounded-md border border-border/50 bg-card p-2 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[10px] font-mono text-muted-foreground">Item #{idx + 1}</span>
                    <button
                      type="button"
                      onClick={() => onChange({ ...value, [k]: v.filter((_, i) => i !== idx) })}
                      className="text-muted-foreground hover:text-destructive cursor-pointer"
                    >
                      <Trash2 className="w-3 h-3" />
                    </button>
                  </div>
                  <DynamicObjectEditor
                    value={item}
                    depth={depth + 1}
                    onChange={(nextItem) => {
                      const nextArr = [...v];
                      nextArr[idx] = nextItem;
                      onChange({ ...value, [k]: nextArr });
                    }}
                  />
                </div>
              ))}
              <Button
                type="button"
                size="xs"
                variant="outline"
                onClick={() => onChange({ ...value, [k]: [...v, {}] })}
              >
                <Plus className="w-3 h-3 mr-1" /> Add Item
              </Button>
            </div>
          ) : v && typeof v === "object" && !Array.isArray(v) ? (
            <DynamicObjectEditor
              value={v as Record<string, unknown>}
              onChange={(nextObj) => onChange({ ...value, [k]: nextObj })}
              depth={depth + 1}
            />
          ) : (
            <JsonFallbackTextarea
              value={v}
              onCommit={(parsed) => onChange({ ...value, [k]: parsed })}
            />
          )}
        </div>
      ))}
      <div className="flex flex-wrap gap-1.5 pt-1">
        <Input
          value={newKey}
          onChange={(e) => setNewKey(e.target.value)}
          placeholder="Add field key..."
          className="h-7 text-xs font-mono flex-1 min-w-[140px]"
        />
        <ShadcnSelect
          size="sm"
          value={newType}
          onValueChange={(v) => setNewType(v as typeof newType)}
          options={["string", "number", "boolean", "list", "object", "null"]}
          className="w-[100px] h-7 text-xs"
          ariaLabel="New field type"
        />
        <Button
          type="button"
          size="xs"
          variant="outline"
          onClick={() => {
            const k = newKey.trim();
            if (!k || k in value) return;
            onChange({ ...value, [k]: defaultForType(newType) });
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

/**
 * Surfaces any extra keys not handled by explicit form sections so no data is ever hidden or omitted.
 */
export function ExtraFieldsCard({
  data,
  knownKeys,
  onChange,
  title = "Additional Fields",
}: {
  data: Record<string, unknown>;
  knownKeys: readonly string[];
  onChange: (next: Record<string, unknown>) => void;
  title?: string;
}) {
  const known = React.useMemo(() => new Set(knownKeys), [knownKeys]);
  const extraEntries = Object.entries(data ?? {}).filter(([k]) => !known.has(k));
  if (extraEntries.length === 0) return null;

  const extraObj = Object.fromEntries(extraEntries);
  return (
    <SectionCard
      title={`${title} (${extraEntries.length})`}
      description="Additional fields found in the source file. Preserved and editable here so nothing is omitted."
    >
      <DynamicObjectEditor
        value={extraObj}
        onChange={(nextExtra) => {
          const base: Record<string, unknown> = {};
          for (const k of Object.keys(data)) {
            if (known.has(k)) base[k] = data[k];
          }
          onChange({ ...base, ...nextExtra });
        }}
      />
    </SectionCard>
  );
}

export function ExtraFieldsAccordion({
  data,
  knownKeys,
  onChange,
  title = "Additional Fields",
  id = "extra_fields",
}: {
  data: Record<string, unknown>;
  knownKeys: readonly string[];
  onChange: (next: Record<string, unknown>) => void;
  title?: string;
  id?: string;
}) {
  const known = React.useMemo(() => new Set(knownKeys), [knownKeys]);
  const extraEntries = Object.entries(data ?? {}).filter(([k]) => !known.has(k));
  if (extraEntries.length === 0) return null;

  const extraObj = Object.fromEntries(extraEntries);
  return (
    <AccordionItem
      id={id}
      title={`${title} (${extraEntries.length})`}
      description="Additional fields found in the source file. Preserved and editable here so nothing is omitted."
    >
      <DynamicObjectEditor
        value={extraObj}
        onChange={(nextExtra) => {
          const base: Record<string, unknown> = {};
          for (const k of Object.keys(data)) {
            if (known.has(k)) base[k] = data[k];
          }
          onChange({ ...base, ...nextExtra });
        }}
      />
    </AccordionItem>
  );
}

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

export function MetaEditorAccordion({
  meta,
  onChange,
  id = "meta",
}: {
  meta: ProvenanceMeta;
  onChange: (next: ProvenanceMeta) => void;
  id?: string;
}) {
  const today = new Date().toISOString().slice(0, 10);
  return (
    <AccordionItem
      id={id}
      title="Record Status & Verification"
      description={
        meta
          ? `Status: ${meta.status ?? "verified"} · Last verified: ${meta.last_verified || "—"} · Source: ${meta.source || "—"}`
          : "Verification tracking used for profile health checks."
      }
      actions={
        <Button
          type="button"
          variant="outline"
          size="xs"
          onClick={() => onChange({ ...meta, last_verified: today })}
        >
          <CalendarCheck2 className="w-3 h-3 mr-1" />
          Verify Today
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
    </AccordionItem>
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
        <code className="text-[11px] font-mono px-2 py-0.5 rounded bg-muted text-foreground/85 break-all">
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
              "inline-flex items-center gap-1 text-[11px] font-medium break-words",
              saveStatus.type === "success"
                ? "text-emerald-600 dark:text-emerald-400"
                : "text-destructive"
            )}
          >
            {saveStatus.type === "success" ? (
              <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
            ) : (
              <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            )}
            <span>{saveStatus.message}</span>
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
