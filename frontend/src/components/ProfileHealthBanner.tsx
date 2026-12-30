import { Link } from "react-router-dom";
import { AlertTriangle, XCircle } from "lucide-react";
import { useProfileHealth } from "@/api/profile";

export function ProfileHealthBanner() {
  const { data, isError } = useProfileHealth();

  if (isError) {
    return (
      <div
        role="alert"
        className="mx-4 mt-3 px-3.5 py-2 rounded-lg border border-red-500/40 bg-red-500/10 text-red-800 dark:text-red-300 text-xs flex items-start gap-2"
      >
        <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
        <p className="leading-snug">
          <span className="font-semibold">Profile health error:</span> Unable to load profile status from backend.
        </p>
      </div>
    );
  }

  if (!data) return null;

  const errors = data.errors ?? [];
  const warnings = data.warnings ?? [];
  const missing = data.missing_private_fields ?? [];
  if (data.ok && errors.length === 0 && warnings.length === 0 && missing.length === 0) return null;

  const hasErrors = !data.ok || errors.length > 0;
  const parts: string[] = [];
  if (errors.length > 0) parts.push(`Errors: ${errors.join(" | ")}`);
  if (missing.length > 0) parts.push(`Missing private fields: ${missing.join(", ")}`);
  if (warnings.length > 0) parts.push(warnings.join(" | "));

  return (
    <div
      role={hasErrors ? "alert" : "status"}
      className={
        hasErrors
          ? "mx-4 mt-3 px-3.5 py-2 rounded-lg border border-red-500/40 bg-red-500/10 text-red-800 dark:text-red-300 text-xs flex items-start gap-2"
          : "mx-4 mt-3 px-3.5 py-2 rounded-lg border border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300 text-xs flex items-start gap-2"
      }
    >
      {hasErrors ? (
        <XCircle className="w-4 h-4 shrink-0 mt-0.5" />
      ) : (
        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
      )}
      <p className="leading-snug flex-1">
        <span className="font-semibold">{hasErrors ? "Profile error:" : "Profile health notice:"}</span>{" "}
        {parts.join(" — ")}
      </p>
      <Link
        to="/profile"
        className="shrink-0 font-semibold underline underline-offset-2 hover:opacity-80"
      >
        Manage Profile
      </Link>
    </div>
  );
}
