import React, { useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Spinner } from "@/components/ui/spinner";
import { downloadResume } from "@/api/queries";
import { usePublicProfile } from "@/api/profile";
import type { DownloadResumeResponse } from "@/types";

interface DownloadResumeButtonProps {
  jobId: string;
  resumePath?: string | null;
  variant?: "button" | "inline" | "icon";
  downloadFn?: (id: string) => Promise<DownloadResumeResponse>;
}

export function DownloadResumeButton({
  jobId,
  resumePath,
  variant = "button",
  downloadFn = downloadResume,
}: DownloadResumeButtonProps) {
  const [status, setStatus] = useState<"idle" | "loading" | "success" | "error">("idle");
  const [message, setMessage] = useState<string>("");
  const inFlightRef = useRef(false);
  const { data: publicProfile } = usePublicProfile();
  const downloadFileName = publicProfile?.resume_download_filename || "resume.pdf";

  useEffect(() => {
    setStatus("idle");
    setMessage("");
    inFlightRef.current = false;
  }, [jobId, resumePath]);

  useEffect(() => {
    if (status === "success" || status === "error") {
      const timer = setTimeout(() => {
        setStatus("idle");
        setMessage("");
      }, 4000);
      return () => clearTimeout(timer);
    }
  }, [status]);

  if (!resumePath) {
    return null;
  }

  const handleDownload = async (e: React.MouseEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (!jobId || inFlightRef.current) return;

    inFlightRef.current = true;
    setStatus("loading");
    setMessage("");
    try {
      const res = await downloadFn(jobId);
      if (!res.success) {
        setStatus("error");
        setMessage(res.error || "Resume not available");
        return;
      }
      setStatus("success");
      setMessage(res.savedPath ? `Saved to ${res.savedPath}` : `Saved to Downloads/${downloadFileName}`);
    } catch (err: unknown) {
      setStatus("error");
      setMessage(err instanceof Error && err.message ? err.message : "Resume not available");
    } finally {
      inFlightRef.current = false;
    }
  };

  if (variant === "icon") {
    return (
      <div className="inline-flex items-center gap-1">
        <button
          type="button"
          onClick={handleDownload}
          disabled={status === "loading"}
          title={
            status === "error"
              ? message || "Resume not available"
              : status === "success"
                ? message
                : `Download ${downloadFileName} to Downloads`
          }
          className={`p-2 rounded-lg transition-colors flex items-center justify-center cursor-pointer disabled:opacity-50 ${
            status === "error"
              ? "text-destructive bg-destructive/10 hover:bg-destructive/20"
              : status === "success"
                ? "text-emerald-600 bg-emerald-500/10"
                : "text-amber-600 hover:text-amber-500 hover:bg-amber-500/10"
          }`}
        >
          {status === "loading" ? (
            <Spinner size="md" label="Downloading resume" />
          ) : status === "success" ? (
            <CheckCircle2 className="w-4 h-4" />
          ) : status === "error" ? (
            <AlertCircle className="w-4 h-4" />
          ) : (
            <Download className="w-4 h-4" />
          )}
        </button>
        {status === "error" && (
          <span className="text-[11px] font-medium text-destructive whitespace-nowrap">
            Resume not available
          </span>
        )}
      </div>
    );
  }

  if (variant === "inline") {
    return (
      <button
        type="button"
        onClick={handleDownload}
        disabled={status === "loading"}
        title={status === "success" ? message : status === "error" ? message : `Download ${downloadFileName} to Downloads`}
        className={`inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-md transition-all border cursor-pointer disabled:cursor-not-allowed font-medium ${
          status === "error"
            ? "bg-destructive/10 text-destructive border-destructive/30"
            : status === "success"
              ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 border-emerald-500/30"
              : "bg-amber-500/10 hover:bg-amber-500/20 text-amber-700 dark:text-amber-400 border-amber-500/25"
        }`}
      >
        {status === "loading" ? (
          <Spinner size="xs" label="Downloading resume" />
        ) : status === "success" ? (
          <CheckCircle2 className="w-3 h-3" />
        ) : status === "error" ? (
          <AlertCircle className="w-3 h-3" />
        ) : (
          <Download className="w-3 h-3" />
        )}
        {status === "loading"
          ? "Downloading..."
          : status === "success"
            ? "Downloaded"
            : status === "error"
              ? "Resume not available"
              : "Download Resume"}
      </button>
    );
  }

  return (
    <Button
      type="button"
      size="sm"
      variant="outline"
      onClick={handleDownload}
      disabled={status === "loading"}
      title={status === "success" ? message : status === "error" ? message : `Download ${downloadFileName} to Downloads`}
      className={`text-xs h-8 px-2.5 whitespace-nowrap shrink-0 font-semibold transition-all ${
        status === "error"
          ? "bg-destructive/10 hover:bg-destructive/15 text-destructive border-destructive/30"
          : status === "success"
            ? "bg-emerald-500/15 hover:bg-emerald-500/20 text-emerald-700 dark:text-emerald-400 border-emerald-500/30"
            : "bg-amber-50/60 hover:bg-amber-100/60 text-amber-700 dark:bg-amber-950/30 dark:hover:bg-amber-900/50 dark:text-amber-300 border-amber-300 dark:border-amber-800"
      }`}
    >
      {status === "loading" ? (
        <Spinner size="sm" className="mr-1.5" label="Downloading resume" />
      ) : status === "success" ? (
        <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
      ) : status === "error" ? (
        <AlertCircle className="w-3.5 h-3.5 mr-1.5" />
      ) : (
        <Download className="w-3.5 h-3.5 mr-1.5" />
      )}
      {status === "loading"
        ? "Downloading..."
        : status === "success"
          ? "Saved to Downloads"
          : status === "error"
            ? "Resume not available"
            : "Download Resume"}
    </Button>
  );
}
