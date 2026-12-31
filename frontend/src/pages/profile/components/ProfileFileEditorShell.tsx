import * as React from "react";
import { FileCode2, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog";
import { ErrorBanner } from "@/components/FeedbackStates";
import { Skeleton } from "@/components/ui/skeleton";
import { useProfileFile, useSaveProfileFile } from "@/api/profileManagement";
import { getApiErrorMessage } from "@/lib/utils";
import { EditorActionBar } from "./FieldPrimitives";
import { RawCodeEditor } from "./RawCodeEditor";

interface ProfileFileEditorShellProps<T> {
  filePath: string;
  renderForm: (data: T, onChange: (next: T) => void) => React.ReactNode;
  defaultMode?: "form" | "raw";
}

export function ProfileFileEditorShell<T extends Record<string, unknown>>({
  filePath,
  renderForm,
  defaultMode = "form",
}: ProfileFileEditorShellProps<T>) {
  const { data: fileRes, isLoading, error, refetch } = useProfileFile<T>(filePath);
  const saveMutation = useSaveProfileFile();

  const [mode, setMode] = React.useState<"form" | "raw">(defaultMode);
  const [draftObj, setDraftObj] = React.useState<T | null>(null);
  const [draftRaw, setDraftRaw] = React.useState<string>("");
  const [baselineRaw, setBaselineRaw] = React.useState<string>("");
  const [saveStatus, setSaveStatus] = React.useState<{ type: "success" | "error"; message: string } | null>(null);
  const [inspectModal, setInspectModal] = React.useState<"schema" | "example" | null>(null);

  const exampleQuery = useProfileFile(inspectModal === "example" ? (fileRes?.examplePath ?? null) : null);

  // Sync draft when filePath changes or a newer server version arrives.
  // Skip resetting when we just saved this exact version locally.
  const lastFileKeyRef = React.useRef<string>("");
  const fileKey = fileRes ? `${fileRes.path}::${fileRes.updatedAt ?? ""}` : "";
  React.useEffect(() => {
    if (!fileRes || !fileKey || lastFileKeyRef.current === fileKey) return;
    lastFileKeyRef.current = fileKey;
    const normalized = fileRes.data
      ? `${JSON.stringify(fileRes.data, null, 2)}\n`
      : fileRes.content;
    setDraftObj(fileRes.data ? structuredClone(fileRes.data) : null);
    setDraftRaw(normalized);
    setBaselineRaw(normalized);
    setSaveStatus(null);
  }, [fileKey, fileRes]);

  const dirty = draftRaw !== baselineRaw;

  const handleFormChange = (next: T) => {
    setDraftObj(next);
    setDraftRaw(`${JSON.stringify(next, null, 2)}\n`);
    if (saveStatus?.type === "success") setSaveStatus(null);
  };

  const handleRawChange = (nextRaw: string) => {
    setDraftRaw(nextRaw);
    try {
      const parsed = JSON.parse(nextRaw) as T;
      setDraftObj(parsed);
    } catch {
      // Keep raw editable even while invalid JSON
    }
    if (saveStatus?.type === "success") setSaveStatus(null);
  };

  const handleModeSwitch = (nextMode: "form" | "raw") => {
    if (nextMode === "form" && mode === "raw") {
      try {
        const parsed = JSON.parse(draftRaw) as T;
        setDraftObj(parsed);
      } catch {
        setSaveStatus({ type: "error", message: "Fix JSON syntax errors before switching to Form mode." });
        return;
      }
    }
    setMode(nextMode);
  };

  const handleRevert = () => {
    if (!fileRes) return;
    const normalized = fileRes.data
      ? `${JSON.stringify(fileRes.data, null, 2)}\n`
      : fileRes.content;
    setDraftObj(fileRes.data ? structuredClone(fileRes.data) : null);
    setDraftRaw(normalized);
    setBaselineRaw(normalized);
    setSaveStatus(null);
  };

  const handleSave = async () => {
    if (!fileRes || !fileRes.writable) return;
    setSaveStatus(null);
    let parsed: T;
    try {
      parsed = JSON.parse(draftRaw) as T;
    } catch (err) {
      setSaveStatus({
        type: "error",
        message: `Invalid JSON: ${err instanceof Error ? err.message : String(err)}`,
      });
      return;
    }

    try {
      const res = await saveMutation.mutateAsync(
        {
          path: filePath,
          data: parsed,
        },
        {
          onSuccess: (saved) => {
            lastFileKeyRef.current = `${saved.path}::${saved.updatedAt ?? ""}`;
          },
        }
      );
      const normalized = res.content || `${JSON.stringify(parsed, null, 2)}\n`;
      lastFileKeyRef.current = `${res.path}::${res.updatedAt ?? ""}`;
      setDraftObj(parsed);
      setDraftRaw(normalized);
      setBaselineRaw(normalized);
      const healthErrors = res.health?.errors?.length ?? 0;
      setSaveStatus({
        type: healthErrors > 0 ? "error" : "success",
        message:
          healthErrors > 0
            ? `Saved (${healthErrors} health error${healthErrors > 1 ? "s" : ""} detected)`
            : `Saved & hot-reloaded (${res.profileHash?.slice(0, 8) ?? "ok"})`,
      });
    } catch (err) {
      setSaveStatus({ type: "error", message: getApiErrorMessage(err, "Failed to save file.") });
    }
  };

  if (isLoading) {
    return (
      <div className="space-y-3">
        <Skeleton className="h-12 w-full rounded-xl" />
        <Skeleton className="h-44 w-full rounded-xl" />
        <Skeleton className="h-44 w-full rounded-xl" />
      </div>
    );
  }

  if (error || !fileRes) {
    return (
      <ErrorBanner
        variant="panel"
        title={`Failed to load profile/${filePath}`}
        message={getApiErrorMessage(error, "File could not be loaded.")}
        onRetry={() => void refetch()}
      />
    );
  }

  return (
    <div className="space-y-4">
      <EditorActionBar
        filePath={filePath}
        dirty={dirty}
        isSaving={saveMutation.isPending}
        writable={fileRes.writable}
        mode={mode}
        onModeChange={handleModeSwitch}
        onSave={() => void handleSave()}
        onRevert={handleRevert}
        saveStatus={saveStatus}
        extraActions={
          <>
            {fileRes.examplePath && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="h-7 text-xs"
                onClick={() => setInspectModal("example")}
              >
                <FileText className="w-3.5 h-3.5 mr-1" />
                Example
              </Button>
            )}
            {fileRes.schema && (
              <Button
                type="button"
                size="sm"
                variant="ghost"
                className="h-7 text-xs"
                onClick={() => setInspectModal("schema")}
              >
                <FileCode2 className="w-3.5 h-3.5 mr-1" />
                Schema
              </Button>
            )}
          </>
        }
      />

      {mode === "raw" || !draftObj ? (
        <RawCodeEditor
          value={draftRaw}
          onChange={fileRes.writable ? handleRawChange : undefined}
          language="json"
          readOnly={!fileRes.writable}
        />
      ) : (
        <div className="space-y-4">{renderForm(draftObj, handleFormChange)}</div>
      )}

      <Dialog open={inspectModal !== null} onOpenChange={(open) => !open && setInspectModal(null)}>
        <DialogContent className="max-w-4xl max-h-[85vh] overflow-hidden flex flex-col">
          <DialogHeader>
            <DialogTitle className="text-base">
              {inspectModal === "schema"
                ? `Schema: profile/${fileRes.schemaPath}`
                : `Example: profile/${fileRes.examplePath}`}
            </DialogTitle>
            <DialogDescription className="text-xs">
              {inspectModal === "schema"
                ? "JSON Schema Draft 2020-12 definition enforced for this profile file."
                : "Committed example template showing structure without real PII."}
            </DialogDescription>
          </DialogHeader>
          <div className="flex-1 overflow-y-auto min-h-0">
            {inspectModal === "schema" ? (
              <RawCodeEditor
                value={JSON.stringify(fileRes.schema, null, 2)}
                language="json"
                readOnly
                minHeight="420px"
              />
            ) : exampleQuery.isLoading ? (
              <Skeleton className="h-64 w-full" />
            ) : (
              <RawCodeEditor
                value={exampleQuery.data?.content ?? ""}
                language="json"
                readOnly
                minHeight="420px"
              />
            )}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
