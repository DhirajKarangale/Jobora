import { Badge } from "@/components/ui/badge";
import type { StructuredJobSections } from "@/api/queries";
import {
  AlertTriangle,
  CheckCircle2,
  Lightbulb,
  ShieldAlert,
  Target,
  TrendingUp,
  XCircle,
} from "lucide-react";

interface MatchingDiagnosticsPanelProps {
  sections: StructuredJobSections;
  matchScore: number | null;
  selectionProbability: number | null;
  shortlistingChances: string | null;
}

const DIMENSION_LABELS: Record<string, string> = {
  mandatory_skills: "Mandatory Skills (35%)",
  experience_years: "Experience Years (15%)",
  responsibilities_alignment: "Responsibilities (15%)",
  projects_practical_depth: "Project Depth (10%)",
  domain_knowledge: "Domain Fit (10%)",
  preferred_qualifications: "Preferred Skills (10%)",
  required_qualifications: "Qualifications (5%)",
};

function scoreBadgeTone(score: number): string {
  if (score >= 80) return "text-emerald-600 dark:text-emerald-400 border-emerald-500/30 bg-emerald-500/10";
  if (score >= 60) return "text-amber-600 dark:text-amber-400 border-amber-500/30 bg-amber-500/10";
  return "text-red-600 dark:text-red-400 border-red-500/30 bg-red-500/10";
}

function barTone(score: number): string {
  if (score >= 80) return "bg-emerald-500";
  if (score >= 60) return "bg-amber-500";
  return "bg-red-500";
}

export function MatchingDiagnosticsPanel({
  sections,
  matchScore,
  selectionProbability,
  shortlistingChances,
}: MatchingDiagnosticsPanelProps) {
  const gapSummary = sections.gapAnalysis?.summary_items || [];
  const hasAnyDiagnostics =
    matchScore !== null ||
    selectionProbability !== null ||
    gapSummary.length > 0 ||
    sections.rejectionReasons.length > 0 ||
    sections.resumeImprovements.length > 0 ||
    sections.missingMandatory.length > 0 ||
    sections.criticalBlockers.length > 0;

  if (!hasAnyDiagnostics) return null;

  const baseScore = sections.baselineMatchScore;
  const baseSel = sections.baselineSelectionProbability;
  const expFit = sections.experienceFit;

  return (
    <div className="space-y-4 rounded-xl border border-border/60 bg-muted/20 p-4">
      <div className="flex items-center justify-between flex-wrap gap-2">
        <span className="text-xs font-bold uppercase tracking-wider text-foreground/80 flex items-center gap-1.5">
          <Target className="w-3.5 h-3.5 text-teal-500" />
          Resume vs. JD Diagnostic Breakdown
        </span>
        {shortlistingChances && (
          <Badge variant="outline" className="text-[10px] font-bold uppercase tracking-wider">
            Shortlist Tier: {shortlistingChances.replace(/_/g, " ")}
          </Badge>
        )}
      </div>

      {/* 1 & 2. Decoupled JD Match Score vs Selection Probability */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
        {matchScore !== null && (
          <div className={`rounded-lg border p-3 ${scoreBadgeTone(matchScore)}`}>
            <div className="text-[10px] font-bold uppercase tracking-wider opacity-80">
              JD Match Score
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="text-2xl font-extrabold">{matchScore.toFixed(1)}%</span>
              {baseScore !== null && Math.abs(baseScore - matchScore) >= 1 && (
                <span className="text-[11px] opacity-80">
                  (Base: {baseScore.toFixed(1)}%)
                </span>
              )}
            </div>
            <p className="text-[11px] opacity-80 mt-0.5">
              Weighted satisfaction of written JD requirements.
            </p>
          </div>
        )}

        {selectionProbability !== null && (
          <div className={`rounded-lg border p-3 ${scoreBadgeTone(selectionProbability)}`}>
            <div className="text-[10px] font-bold uppercase tracking-wider opacity-80 flex items-center gap-1">
              <TrendingUp className="w-3 h-3" />
              Est. Selection Probability
            </div>
            <div className="mt-1 flex items-baseline gap-2">
              <span className="text-2xl font-extrabold">{selectionProbability.toFixed(1)}%</span>
              {baseSel !== null && Math.abs(baseSel - selectionProbability) >= 1 && (
                <span className="text-[11px] opacity-80">
                  (Base: {baseSel.toFixed(1)}%)
                </span>
              )}
            </div>
            <p className="text-[11px] opacity-80 mt-0.5">
              Shortlist odds factoring YOE, blockers, degree & domain.
            </p>
          </div>
        )}
      </div>

      {sections.resumeMatchSummary && (
        <p className="text-xs text-muted-foreground leading-relaxed bg-background/60 rounded-lg p-2.5 border border-border/40">
          {sections.resumeMatchSummary}
        </p>
      )}

      {/* Dimension Scores */}
      {sections.dimensionScores && Object.keys(sections.dimensionScores).length > 0 && (
        <div className="space-y-2">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            Dimension Scores
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-x-4 gap-y-2">
            {Object.entries(sections.dimensionScores).map(([key, val]) => {
              const num = typeof val === "number" ? val : Number(val);
              if (!Number.isFinite(num)) return null;
              return (
                <div key={key} className="space-y-1">
                  <div className="flex justify-between text-[11px]">
                    <span className="text-foreground/80 font-medium">
                      {DIMENSION_LABELS[key] || key.replace(/_/g, " ")}
                    </span>
                    <span className="font-bold">{Math.round(num)}%</span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-muted overflow-hidden">
                    <div
                      className={`h-full rounded-full ${barTone(num)}`}
                      style={{ width: `${Math.max(2, Math.min(100, num))}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Experience Check */}
      {expFit && expFit.required_min_years !== null && expFit.required_min_years !== undefined && (
        <div className="text-xs bg-background/60 rounded-lg p-2.5 border border-border/40 flex flex-wrap gap-3 items-center justify-between">
          <span>
            <strong className="text-foreground">Work Experience Check:</strong>{" "}
            {expFit.candidate_effective_years ?? 0}y evidenced
            {typeof expFit.relevant_years_estimate === "number"
              ? ` (~${expFit.relevant_years_estimate}y core stack)`
              : ""}{" "}
            vs {expFit.required_min_years}y required
          </span>
          {expFit.meets_experience === false ? (
            <Badge variant="outline" className="text-[10px] border-red-500/30 text-red-600 dark:text-red-400 bg-red-500/10">
              Gap: {expFit.exp_gap_years ?? 0}y
            </Badge>
          ) : (
            <Badge variant="outline" className="text-[10px] border-emerald-500/30 text-emerald-600 dark:text-emerald-400 bg-emerald-500/10">
              Meets YOE
            </Badge>
          )}
        </div>
      )}

      {/* Keyword Coverage: Matched / Partial / Missing Mandatory */}
      {(sections.matchedKeywords.length > 0 || sections.partialMatches.length > 0 || sections.missingMandatory.length > 0) && (
        <div className="space-y-2 text-xs">
          {sections.matchedKeywords.length > 0 && (
            <div className="flex flex-wrap gap-1.5 items-center">
              <span className="inline-flex items-center gap-1 font-semibold text-emerald-600 dark:text-emerald-400 mr-1">
                <CheckCircle2 className="w-3.5 h-3.5" /> Matched:
              </span>
              {sections.matchedKeywords.slice(0, 14).map((kw, i) => (
                <Badge key={i} variant="secondary" className="text-[10px] bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/20">
                  {kw}
                </Badge>
              ))}
            </div>
          )}
          {sections.partialMatches.length > 0 && (
            <div className="flex flex-wrap gap-1.5 items-center">
              <span className="inline-flex items-center gap-1 font-semibold text-amber-600 dark:text-amber-400 mr-1">
                <AlertTriangle className="w-3.5 h-3.5" /> Partial / Adjacent:
              </span>
              {sections.partialMatches.slice(0, 10).map((kw, i) => (
                <Badge key={i} variant="secondary" className="text-[10px] bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/20">
                  {kw}
                </Badge>
              ))}
            </div>
          )}
          {sections.missingMandatory.length > 0 && (
            <div className="flex flex-wrap gap-1.5 items-center">
              <span className="inline-flex items-center gap-1 font-semibold text-red-600 dark:text-red-400 mr-1">
                <XCircle className="w-3.5 h-3.5" /> Missing Mandatory:
              </span>
              {sections.missingMandatory.slice(0, 10).map((kw, i) => (
                <Badge key={i} variant="secondary" className="text-[10px] bg-red-500/10 text-red-700 dark:text-red-300 border-red-500/20">
                  {kw}
                </Badge>
              ))}
            </div>
          )}
        </div>
      )}

      {/* 3. Detailed Gap Analysis */}
      {gapSummary.length > 0 && (
        <div className="space-y-1.5">
          <div className="text-[11px] font-bold uppercase tracking-wider text-amber-600 dark:text-amber-400 flex items-center gap-1.5">
            <AlertTriangle className="w-3.5 h-3.5" />
            Detailed Gap Analysis
          </div>
          <ul className="list-disc list-inside space-y-1 text-xs text-foreground/85">
            {gapSummary.map((item, idx) => (
              <li key={idx} className="leading-relaxed">{item}</li>
            ))}
          </ul>
        </div>
      )}

      {/* 4. Rejection Reasons & Critical Blockers */}
      {(sections.rejectionReasons.length > 0 || sections.criticalBlockers.length > 0) && (
        <div className="space-y-1.5 rounded-lg border border-red-500/25 bg-red-500/5 p-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-red-600 dark:text-red-400 flex items-center gap-1.5">
            <ShieldAlert className="w-3.5 h-3.5" />
            Rejection Risks & Score Reducers
          </div>
          <ul className="list-disc list-inside space-y-1 text-xs text-foreground/90">
            {(sections.rejectionReasons.length > 0 ? sections.rejectionReasons : sections.criticalBlockers).map((reason, idx) => (
              <li key={idx} className="leading-relaxed">{reason}</li>
            ))}
          </ul>
        </div>
      )}

      {/* 5. Actionable Resume Improvements */}
      {sections.resumeImprovements.length > 0 && (
        <div className="space-y-1.5 rounded-lg border border-indigo-500/25 bg-indigo-500/5 p-3">
          <div className="text-[11px] font-bold uppercase tracking-wider text-indigo-600 dark:text-indigo-400 flex items-center gap-1.5">
            <Lightbulb className="w-3.5 h-3.5" />
            Resume Improvement Actions
          </div>
          <ul className="list-disc list-inside space-y-1 text-xs text-foreground/90">
            {sections.resumeImprovements.map((tip, idx) => (
              <li key={idx} className="leading-relaxed">{tip}</li>
            ))}
          </ul>
        </div>
      )}

      {sections.unverifiedClaims.length > 0 && (
        <div className="text-[11px] text-amber-700 dark:text-amber-300 bg-amber-500/10 border border-amber-500/25 rounded-lg p-2.5">
          <strong>Truthfulness Flag:</strong> Tailored resume contains unverified terms not matched cleanly to profile baseline:{" "}
          {sections.unverifiedClaims.join(", ")}
        </div>
      )}
    </div>
  );
}
