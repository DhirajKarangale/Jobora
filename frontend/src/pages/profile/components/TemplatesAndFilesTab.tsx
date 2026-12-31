import * as React from "react";
import { BookOpen, Columns2, Download, Eye, FileCode2, FileJson, FileText, Pencil, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/FeedbackStates";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { Skeleton } from "@/components/ui/skeleton";
import {
  createResumeTemplate,
  deleteResumeTemplate,
  useProfileFile,
  useSaveProfileFile,
  type ProfileFileMeta,
  type ProfileOverviewResponse,
} from "@/api/profileManagement";
import { cn, getApiErrorMessage } from "@/lib/utils";
import { SectionCard } from "./FieldPrimitives";
import { RawCodeEditor } from "./RawCodeEditor";
import { MarkdownRenderer } from "./MarkdownRenderer";
import { ResumeDocumentPreview, ResumeVisualEditor } from "./ResumeDocumentPreview";

function TextFileEditor({
  filePath,
  language,
  writable = true,
  onSaved,
  extraActions,
}: {
  filePath: string;
  language: "json" | "latex" | "markdown";
  writable?: boolean;
  onSaved?: () => void;
  extraActions?: React.ReactNode;
}) {
  const { data: fileRes, isLoading, error, refetch } = useProfileFile(filePath);
  const saveMutation = useSaveProfileFile();
  const [draft, setDraft] = React.useState("");
  const [baseline, setBaseline] = React.useState("");
  const [status, setStatus] = React.useState<{ type: "success" | "error"; message: string } | null>(null);
  const [mdMode, setMdMode] = React.useState<"preview" | "split" | "edit">("preview");
  const [texMode, setTexMode] = React.useState<"preview" | "visual" | "split" | "source">("preview");

  const keyRef = React.useRef("");
  const fileKey = fileRes ? `${fileRes.path}::${fileRes.updatedAt ?? ""}` : "";
  React.useEffect(() => {
    if (!fileRes || !fileKey || keyRef.current === fileKey) return;
    keyRef.current = fileKey;
    setDraft(fileRes.content);
    setBaseline(fileRes.content);
    setStatus(null);
  }, [fileKey, fileRes]);

  const dirty = draft !== baseline;

  const handleSave = async () => {
    setStatus(null);
    try {
      const payload = { path: filePath, content: draft };
      const res = await saveMutation.mutateAsync(payload, {
        onSuccess: (saved) => {
          keyRef.current = `${saved.path}::${saved.updatedAt ?? ""}`;
        },
      });
      keyRef.current = `${res.path}::${res.updatedAt ?? ""}`;
      setBaseline(res.content);
      setDraft(res.content);
      setStatus({
        type: (res.health?.errors?.length ?? 0) > 0 ? "error" : "success",
        message:
          (res.health?.errors?.length ?? 0) > 0
            ? `Saved (${res.health.errors!.length} health error(s))`
            : `Saved & hot-reloaded (${res.profileHash?.slice(0, 8) ?? "ok"})`,
      });
      onSaved?.();
    } catch (err) {
      setStatus({ type: "error", message: getApiErrorMessage(err, "Failed to save file.") });
    }
  };

  if (isLoading) return <Skeleton className="h-96 w-full rounded-xl" />;
  if (error || !fileRes) {
    return (
      <ErrorBanner
        variant="panel"
        title={`Could not load profile/${filePath}`}
        message={getApiErrorMessage(error, "File not available.")}
        onRetry={() => void refetch()}
      />
    );
  }

  return (
    <div className="space-y-3">
      <div className="sticky top-0 z-20 rounded-xl border border-border/70 bg-background/95 backdrop-blur-md px-3.5 py-2.5 shadow-sm flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 flex-wrap min-w-0">
          <code className="text-[11px] font-mono px-2 py-0.5 rounded bg-muted break-all">profile/{filePath}</code>
          {!writable && <Badge variant="outline" className="text-[10px]">Read-only</Badge>}
          {dirty && writable && (
            <Badge className="bg-amber-500/15 text-amber-700 dark:text-amber-300 border-amber-500/30 text-[10px]">
              Unsaved changes
            </Badge>
          )}
          {status && (
            <span
              className={cn(
                "text-[11px] font-medium break-words",
                status.type === "success" ? "text-emerald-600 dark:text-emerald-400" : "text-destructive"
              )}
            >
              {status.message}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 flex-wrap">
          {extraActions}
          {language === "latex" && (
            <div className="inline-flex rounded-lg border border-border/60 p-0.5 bg-muted/40">
              <button
                type="button"
                onClick={() => setTexMode("preview")}
                className={cn(
                  "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                  texMode === "preview"
                    ? "bg-background text-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <Eye className="w-3 h-3" />
                PDF Preview
              </button>
              {writable && (
                <>
                  <button
                    type="button"
                    onClick={() => setTexMode("visual")}
                    className={cn(
                      "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                      texMode === "visual"
                        ? "bg-background text-foreground shadow-xs"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Pencil className="w-3 h-3" />
                    Visual Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => setTexMode("split")}
                    className={cn(
                      "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                      texMode === "split"
                        ? "bg-background text-foreground shadow-xs"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Columns2 className="w-3 h-3" />
                    Split
                  </button>
                </>
              )}
              <button
                type="button"
                onClick={() => setTexMode("source")}
                className={cn(
                  "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                  texMode === "source"
                    ? "bg-background text-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <FileCode2 className="w-3 h-3" />
                LaTeX
              </button>
            </div>
          )}
          {language === "markdown" && (
            <div className="inline-flex rounded-lg border border-border/60 p-0.5 bg-muted/40">
              <button
                type="button"
                onClick={() => setMdMode("preview")}
                className={cn(
                  "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                  mdMode === "preview"
                    ? "bg-background text-foreground shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                <Eye className="w-3 h-3" />
                Preview
              </button>
              {writable && (
                <>
                  <button
                    type="button"
                    onClick={() => setMdMode("split")}
                    className={cn(
                      "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                      mdMode === "split"
                        ? "bg-background text-foreground shadow-xs"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Columns2 className="w-3 h-3" />
                    Split
                  </button>
                  <button
                    type="button"
                    onClick={() => setMdMode("edit")}
                    className={cn(
                      "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                      mdMode === "edit"
                        ? "bg-background text-foreground shadow-xs"
                        : "text-muted-foreground hover:text-foreground"
                    )}
                  >
                    <Pencil className="w-3 h-3" />
                    Edit
                  </button>
                </>
              )}
              {!writable && (
                <button
                  type="button"
                  onClick={() => setMdMode("edit")}
                  className={cn(
                    "px-2 py-1 rounded-md text-[11px] font-medium inline-flex items-center gap-1 transition-colors cursor-pointer",
                    mdMode === "edit"
                      ? "bg-background text-foreground shadow-xs"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  <FileCode2 className="w-3 h-3" />
                  Source
                </button>
              )}
            </div>
          )}
          {writable && (
            <>
              <Button
                type="button"
                size="sm"
                variant="outline"
                disabled={!dirty || saveMutation.isPending}
                onClick={() => {
                  setDraft(baseline);
                  setStatus(null);
                }}
                className="h-7 text-xs"
              >
                <RotateCcw className="w-3.5 h-3.5 mr-1" />
                Revert
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={!dirty || saveMutation.isPending}
                onClick={() => void handleSave()}
                className="h-7 text-xs bg-indigo-600 hover:bg-indigo-700 text-white"
              >
                {saveMutation.isPending ? (
                  <>
                    <Spinner size="sm" className="mr-1.5" /> Saving...
                  </>
                ) : (
                  <>
                    <Save className="w-3.5 h-3.5 mr-1" /> Save
                  </>
                )}
              </Button>
            </>
          )}
        </div>
      </div>

      {language === "latex" && texMode === "preview" ? (
        <ResumeDocumentPreview
          source={draft}
          title={filePath.split("/").pop() || "Resume"}
        />
      ) : language === "latex" && texMode === "visual" && writable ? (
        <ResumeVisualEditor
          source={draft}
          onChange={setDraft}
          readOnly={!writable}
        />
      ) : language === "latex" && texMode === "split" && writable ? (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
          <RawCodeEditor
            value={draft}
            onChange={setDraft}
            language="latex"
            minHeight="660px"
          />
          <ResumeDocumentPreview
            source={draft}
            title={filePath.split("/").pop() || "Resume"}
          />
        </div>
      ) : language === "markdown" && mdMode === "preview" ? (
        <div className="rounded-xl border border-border/70 bg-card p-6 shadow-xs">
          <MarkdownRenderer content={draft} />
        </div>
      ) : language === "markdown" && mdMode === "split" && writable ? (
        <div className="grid grid-cols-1 xl:grid-cols-2 gap-4 items-start">
          <RawCodeEditor
            value={draft}
            onChange={setDraft}
            language="markdown"
            minHeight="580px"
          />
          <div className="rounded-xl border border-border/70 bg-card p-5 shadow-xs min-h-[580px]">
            <div className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground mb-3 pb-2 border-b border-border/50 flex items-center gap-1.5">
              <BookOpen className="w-3.5 h-3.5 text-indigo-500" />
              Live Rendered Preview
            </div>
            <MarkdownRenderer content={draft} />
          </div>
        </div>
      ) : (
        <RawCodeEditor
          value={draft}
          onChange={writable ? setDraft : undefined}
          language={language}
          readOnly={!writable}
          minHeight="580px"
        />
      )}
    </div>
  );
}

/* ---------------- RESUME CREATION RULES MARKDOWN ---------------- */
export function ResumeCreationRulesEditor() {
  return (
    <TextFileEditor
      filePath="rules/resume_creation_rules.md"
      language="markdown"
      writable
    />
  );
}

/* ---------------- RESUME TEMPLATES (.TEX) ---------------- */
export function ResumeTemplatesTab({
  overview,
  onOverviewRefresh,
}: {
  overview: ProfileOverviewResponse;
  onOverviewRefresh: () => void;
}) {
  const templates = overview.templates ?? [];
  const defaultTemplate = templates.find((t) => !t.isMasterTemplate) ?? templates[0] ?? null;
  const [selectedPath, setSelectedPath] = React.useState<string | null>(defaultTemplate?.path ?? null);
  const [newName, setNewName] = React.useState("");
  const [creating, setCreating] = React.useState(false);
  const [actionError, setActionError] = React.useState<string | null>(null);
  const [deleteTarget, setDeleteTarget] = React.useState<ProfileFileMeta | null>(null);

  const activePath = templates.some((t) => t.path === selectedPath)
    ? selectedPath
    : (defaultTemplate?.path ?? null);
  const selectedMeta = templates.find((t) => t.path === activePath) ?? null;

  const handleCreate = async () => {
    if (!newName.trim()) return;
    setCreating(true);
    setActionError(null);
    try {
      const res = await createResumeTemplate({ name: newName.trim() });
      setNewName("");
      onOverviewRefresh();
      setSelectedPath(res.path);
    } catch (err) {
      setActionError(getApiErrorMessage(err, "Failed to create template."));
    } finally {
      setCreating(false);
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    const fileName = deleteTarget.path.split("/").pop() || "";
    await deleteResumeTemplate(fileName);
    onOverviewRefresh();
  };

  return (
    <div className="space-y-4">
      <SectionCard
        title={`Resume Preview & Templates (${templates.length})`}
        description="Preview your resumes in a PDF-like document view. Switch between PDF Preview, Visual Edit, Split (live preview + LaTeX), and raw LaTeX — then save directly to disk."
        actions={
          <div className="flex items-center gap-1.5">
            <Input
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void handleCreate();
                }
              }}
              placeholder="new_track_name"
              className="h-7 text-xs w-40 font-mono"
            />
            <Button type="button" size="xs" disabled={creating || !newName.trim()} onClick={() => void handleCreate()}>
              {creating ? <Spinner size="sm" className="mr-1" /> : <Plus className="w-3 h-3 mr-1" />}
              New Template
            </Button>
          </div>
        }
      >
        {actionError && <ErrorBanner variant="inline" message={actionError} />}
        <div className="flex flex-wrap gap-2">
          {templates.map((tpl) => {
            const active = tpl.path === activePath;
            return (
              <button
                key={tpl.path}
                type="button"
                onClick={() => setSelectedPath(tpl.path)}
                className={cn(
                  "px-3 py-2 rounded-lg border text-left transition-all cursor-pointer flex items-center gap-2",
                  active
                    ? "bg-indigo-500/10 border-indigo-500/40 text-indigo-700 dark:text-indigo-300"
                    : "bg-background/60 border-border/60 hover:bg-muted/40"
                )}
              >
                <FileCode2 className="w-3.5 h-3.5 shrink-0" />
                <div>
                  <div className="text-xs font-mono font-semibold">{tpl.path.split("/").pop()}</div>
                  <div className="flex items-center gap-1 mt-0.5 flex-wrap">
                    {tpl.isMasterTemplate && (
                      <Badge className="text-[9px] px-1.5 py-0 bg-purple-500/15 text-purple-700 dark:text-purple-300 border-purple-500/30">
                        MASTER
                      </Badge>
                    )}
                    {(tpl.trackIds ?? []).map((tid) => (
                      <Badge key={tid} variant="secondary" className="text-[9px] px-1.5 py-0">
                        {tid}
                      </Badge>
                    ))}
                  </div>
                </div>
              </button>
            );
          })}
        </div>
      </SectionCard>

      {selectedMeta && (
        <TextFileEditor
          filePath={selectedMeta.path}
          language="latex"
          writable={selectedMeta.writable}
          onSaved={onOverviewRefresh}
          extraActions={
            !selectedMeta.isMasterTemplate && (selectedMeta.trackIds?.length ?? 0) === 0 ? (
              <Button
                type="button"
                size="xs"
                variant="destructive"
                onClick={() => setDeleteTarget(selectedMeta)}
              >
                <Trash2 className="w-3 h-3 mr-1" /> Delete
              </Button>
            ) : undefined
          }
        />
      )}

      <ConfirmDialog
        open={deleteTarget !== null}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        variant="destructive"
        title="Delete Resume Template?"
        description={`This will permanently remove profile/${deleteTarget?.path ?? ""} from disk.`}
        confirmLabel="Delete Template"
        onConfirm={handleDelete}
      />
    </div>
  );
}

/* ---------------- EXAMPLES, SCHEMAS, MANIFEST & GENERATED ---------------- */
export function ExamplesAndSchemasTab({
  overview,
  isExporting,
  onExportSummary,
  onOverviewRefresh,
  initialGroup,
  initialPath,
}: {
  overview: ProfileOverviewResponse;
  isExporting: boolean;
  onExportSummary: () => void;
  onOverviewRefresh: () => void;
  initialGroup?: "examples" | "schemas" | "manifest" | "generated" | "docs";
  initialPath?: string | null;
}) {
  const [group, setGroup] = React.useState<"examples" | "schemas" | "manifest" | "generated" | "docs">(
    initialGroup ?? "docs"
  );
  const filesByGroup: Record<typeof group, ProfileFileMeta[]> = {
    docs: overview.docs ?? [],
    examples: overview.examples ?? [],
    schemas: overview.schemas ?? [],
    manifest: [overview.manifest],
    generated: overview.generated ?? [],
  };

  const list = filesByGroup[group];
  const [selectedPath, setSelectedPath] = React.useState<string | null>(initialPath ?? list[0]?.path ?? null);
  const activePath = list.some((f) => f.path === selectedPath) ? selectedPath : (list[0]?.path ?? null);
  const selected = list.find((f) => f.path === activePath) ?? null;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["docs", `Docs (${(overview.docs ?? []).length})`],
              ["examples", `Examples (${overview.examples.length})`],
              ["schemas", `JSON Schemas (${overview.schemas.length})`],
              ["manifest", "manifest.json"],
              ["generated", "Generated Summary"],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setGroup(id)}
              className={cn(
                "px-3 py-1.5 rounded-lg text-xs font-semibold border transition-colors cursor-pointer",
                group === id
                  ? "bg-indigo-500/10 text-indigo-600 dark:text-indigo-400 border-indigo-500/30"
                  : "bg-card text-muted-foreground border-border/60 hover:text-foreground"
              )}
            >
              {label}
            </button>
          ))}
        </div>

        {group === "generated" && (
          <Button type="button" size="sm" disabled={isExporting} onClick={onExportSummary} className="h-8 text-xs">
            {isExporting ? <Spinner size="sm" className="mr-1.5" /> : <Download className="w-3.5 h-3.5 mr-1" />}
            Regenerate profile_summary.md
          </Button>
        )}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-start">
        <div className="lg:col-span-4 rounded-xl border border-border/70 bg-card p-2 space-y-1">
          {list.map((f) => (
            <button
              key={f.path}
              type="button"
              onClick={() => setSelectedPath(f.path)}
              className={cn(
                "w-full text-left px-2.5 py-2 rounded-lg text-xs transition-colors flex items-start gap-2 cursor-pointer",
                f.path === activePath
                  ? "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 font-semibold"
                  : "hover:bg-muted/50 text-foreground/85"
              )}
            >
              {f.kind === "json" ? (
                <FileJson className="w-3.5 h-3.5 shrink-0 text-indigo-500 mt-0.5" />
              ) : f.kind === "latex" ? (
                <FileCode2 className="w-3.5 h-3.5 shrink-0 text-purple-500 mt-0.5" />
              ) : (
                <FileText className="w-3.5 h-3.5 shrink-0 text-emerald-500 mt-0.5" />
              )}
              <div className="min-w-0 flex-1">
                <div className="font-mono text-[11px] break-all">{f.path}</div>
                {f.description && (
                  <div className="text-[10px] font-normal text-muted-foreground mt-0.5 break-words">{f.description}</div>
                )}
                {!f.exists && (
                  <span className="text-[10px] text-amber-600 dark:text-amber-400">Not generated yet</span>
                )}
              </div>
            </button>
          ))}
        </div>

        <div className="lg:col-span-8 min-w-0">
          {selected ? (
            selected.exists ? (
              <TextFileEditor
                filePath={selected.path}
                language={selected.kind}
                writable={selected.writable}
                onSaved={onOverviewRefresh}
              />
            ) : (
              <SectionCard title={selected.path}>
                <p className="text-xs text-muted-foreground">
                  This file does not exist yet on disk. Click &ldquo;Regenerate profile_summary.md&rdquo; to export it from <code>profile/core/*.json</code>.
                </p>
              </SectionCard>
            )
          ) : null}
        </div>
      </div>
    </div>
  );
}
