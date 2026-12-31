import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BASE_URL, ENDPOINTS } from "./constants";
import { api } from "./queries";
import type { ProfileHealthResponse } from "./profile";

export type ProfileFileGroup =
  | "core"
  | "rules"
  | "templates"
  | "examples"
  | "schemas"
  | "generated"
  | "manifest"
  | "docs";

export type ProfileFileKind = "json" | "markdown" | "latex";

export interface ProfileFileMeta {
  key: string;
  label: string;
  path: string;
  group: ProfileFileGroup;
  kind: ProfileFileKind;
  exists: boolean;
  writable: boolean;
  sizeBytes: number;
  updatedAt: string | null;
  schemaPath: string | null;
  examplePath: string | null;
  lastVerified: string | null;
  status: string | null;
  isMasterTemplate?: boolean;
  trackIds?: string[];
  description?: string;
}

export interface ProfileOverviewResponse {
  profileRoot: string;
  profileHash: string | null;
  health: ProfileHealthResponse;
  core: ProfileFileMeta[];
  rules: ProfileFileMeta[];
  templates: ProfileFileMeta[];
  examples: ProfileFileMeta[];
  schemas: ProfileFileMeta[];
  generated: ProfileFileMeta[];
  docs?: ProfileFileMeta[];
  manifest: ProfileFileMeta;
  summaryCounts: Record<string, number>;
}

export interface ProfileFileResponse<T = unknown> {
  path: string;
  kind: ProfileFileKind;
  group: ProfileFileGroup;
  writable: boolean;
  content: string;
  data: T | null;
  schemaPath: string | null;
  schema: Record<string, unknown> | null;
  examplePath: string | null;
  sizeBytes: number;
  updatedAt: string | null;
}

export interface SaveProfileFileResponse<T = unknown> {
  ok: boolean;
  path: string;
  kind: ProfileFileKind;
  content: string;
  data: T | null;
  sizeBytes: number;
  updatedAt: string | null;
  profileHash: string | null;
  health: ProfileHealthResponse;
}

export interface ValidateProfileResponse extends ProfileHealthResponse {
  engine: "python" | "node";
  note?: string;
}

export interface ExportSummaryResponse {
  ok: boolean;
  path: string;
  content: string;
  sizeBytes: number;
  updatedAt: string | null;
  downloadFileName?: string;
  savedPath?: string;
}

export interface CreatedResumeItem {
  id: string;
  fileName: string;
  relativePath: string;
  category: "pipeline" | "external";
  sizeBytes: number;
  createdAt: string;
  updatedAt: string;
  isReferenced: boolean;
  linkedJob: {
    id: string;
    company: string | null;
    role: string | null;
    source: string | null;
    fitResume: string | null;
    status: string | null;
    selectionProbability: number | null;
    addedDate: string | null;
    appliedDate: string | null;
    portalLink: string | null;
    applyLink: string | null;
  } | null;
  linkedWorkflow: {
    id: string;
    title: string;
    company: string | null;
    role: string | null;
    selectedProfile: string | null;
    matchTier: string | null;
    finalMatchScore: number | null;
    finalSelectionProbability: number | null;
    shortlistingChances: string | null;
    jobStatus: string | null;
    jobRecordId: string | null;
    status: string;
    pageCount: number;
    createdAt: string | null;
  } | null;
}

export interface CreatedResumesResponse {
  resumes: CreatedResumeItem[];
  total: number;
}

export async function fetchProfileOverview(): Promise<ProfileOverviewResponse> {
  const { data } = await api.get<ProfileOverviewResponse>(ENDPOINTS.PROFILE_MANAGE_OVERVIEW);
  return data;
}

export async function fetchProfileFile<T = unknown>(filePath: string): Promise<ProfileFileResponse<T>> {
  const { data } = await api.get<ProfileFileResponse<T>>(ENDPOINTS.PROFILE_MANAGE_FILE, {
    params: { path: filePath },
  });
  return data;
}

export async function saveProfileFile<T = unknown>(payload: {
  path: string;
  data?: T;
  content?: string;
}): Promise<SaveProfileFileResponse<T>> {
  const { data } = await api.put<SaveProfileFileResponse<T>>(ENDPOINTS.PROFILE_MANAGE_FILE, payload);
  return data;
}

export async function createResumeTemplate(payload: { name: string; content?: string }) {
  const { data } = await api.post<{
    ok: boolean;
    path: string;
    fileName: string;
    profileHash: string | null;
    health: ProfileHealthResponse;
  }>(ENDPOINTS.PROFILE_MANAGE_TEMPLATES, payload);
  return data;
}

export async function deleteResumeTemplate(filename: string) {
  const { data } = await api.delete<{
    ok: boolean;
    deletedPath: string;
    profileHash: string | null;
    health: ProfileHealthResponse;
  }>(ENDPOINTS.PROFILE_MANAGE_TEMPLATE(filename));
  return data;
}

export async function runProfileValidation(): Promise<ValidateProfileResponse> {
  const { data } = await api.post<ValidateProfileResponse>(ENDPOINTS.PROFILE_MANAGE_VALIDATE);
  return data;
}

export async function exportProfileSummary(): Promise<ExportSummaryResponse> {
  const { data } = await api.post<ExportSummaryResponse>(ENDPOINTS.PROFILE_MANAGE_EXPORT_SUMMARY);
  return data;
}

export async function fetchCreatedResumes(): Promise<CreatedResumesResponse> {
  const { data } = await api.get<CreatedResumesResponse>(ENDPOINTS.PROFILE_MANAGE_RESUMES);
  return data;
}

export function getCreatedResumeFileUrl(relativePath: string, inline = true): string {
  const params = new URLSearchParams({
    path: relativePath,
    inline: inline ? "1" : "0",
  });
  return `${BASE_URL}${ENDPOINTS.PROFILE_MANAGE_RESUME_FILE}?${params.toString()}`;
}

export async function saveCreatedResumeToDownloads(relativePath: string) {
  const { data } = await api.post<{ success: boolean; fileName: string; savedPath: string }>(
    ENDPOINTS.PROFILE_MANAGE_RESUME_DOWNLOAD,
    { path: relativePath }
  );
  return data;
}

export async function deleteCreatedResume(relativePath: string, force = false) {
  const { data } = await api.delete<{ ok: boolean; deletedPath: string }>(
    ENDPOINTS.PROFILE_MANAGE_RESUMES,
    { params: { path: relativePath, force: force ? "1" : "0" } }
  );
  return data;
}

export function useProfileOverview() {
  return useQuery({
    queryKey: ["profile", "manage", "overview"],
    queryFn: fetchProfileOverview,
    staleTime: 30_000,
    retry: 1,
  });
}

export function useProfileFile<T = unknown>(filePath: string | null) {
  return useQuery({
    queryKey: ["profile", "manage", "file", filePath],
    queryFn: () => fetchProfileFile<T>(filePath!),
    enabled: Boolean(filePath),
    staleTime: 30_000,
    retry: 1,
  });
}

export function useSaveProfileFile() {
  const queryClient = useQueryClient();
  return useMutation<
    SaveProfileFileResponse<unknown>,
    Error,
    { path: string; data?: unknown; content?: string }
  >({
    mutationFn: (payload) => saveProfileFile(payload),
    onSuccess: (res) => {
      queryClient.setQueryData(["profile", "manage", "file", res.path], (prev: ProfileFileResponse | undefined) =>
        prev
          ? {
              ...prev,
              content: res.content,
              data: res.data,
              sizeBytes: res.sizeBytes,
              updatedAt: res.updatedAt,
            }
          : prev
      );
      void queryClient.invalidateQueries({ queryKey: ["profile", "manage", "overview"] });
      void queryClient.invalidateQueries({ queryKey: ["profile", "public"] });
      void queryClient.invalidateQueries({ queryKey: ["profile", "tracks"] });
      void queryClient.invalidateQueries({ queryKey: ["profile", "health"] });
    },
  });
}

export function useCreatedResumes(enabled = true) {
  return useQuery({
    queryKey: ["profile", "manage", "resumes"],
    queryFn: fetchCreatedResumes,
    enabled,
    staleTime: 15_000,
    retry: 1,
  });
}
