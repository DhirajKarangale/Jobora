import { useQuery } from "@tanstack/react-query";
import { ENDPOINTS } from "./constants";
import { api } from "./queries";

export interface PublicProfileLink {
  url: string;
  display: string;
  label: string;
}

export interface ProfileTrackSummary {
  id: string;
  display_name: string;
  priority: number;
  is_fallback: boolean;
}

export interface ProfilePortalSummary {
  key: string;
  display_name: string;
  job_url_prefix: string | null;
}

export interface PublicProfileSnapshot {
  display_name: string;
  preferred_first_name: string;
  initials: string;
  current_location: string;
  resume_download_filename: string;
  employment_types?: string[];
  links: Record<string, PublicProfileLink>;
  tracks: ProfileTrackSummary[];
  fallback_track: string;
  portals?: ProfilePortalSummary[];
  target_pages?: number;
  max_optimization_attempts?: number;
  min_jd_chars?: number;
  email_signoff_prefix?: string;
  profile_hash: string;
}

export interface ProfileTracksResponse {
  tracks: ProfileTrackSummary[];
  fallback_track: string;
  profile_hash: string;
}

export async function fetchPublicProfile(): Promise<PublicProfileSnapshot> {
  const { data } = await api.get<PublicProfileSnapshot>(ENDPOINTS.PROFILE_PUBLIC);
  return data;
}

export async function fetchProfileTracks(): Promise<ProfileTracksResponse> {
  const { data } = await api.get<ProfileTracksResponse>(ENDPOINTS.PROFILE_TRACKS);
  return data;
}

export function usePublicProfile() {
  return useQuery({
    queryKey: ["profile", "public"],
    queryFn: fetchPublicProfile,
    staleTime: 5 * 60 * 1000,
    retry: 1,
  });
}

export interface ProfileHealthResponse {
  ok: boolean;
  profile_hash: string | null;
  errors?: string[];
  warnings: string[];
  missing_private_fields: string[];
}

export async function fetchProfileHealth(): Promise<ProfileHealthResponse> {
  const { data } = await api.get<ProfileHealthResponse>(ENDPOINTS.PROFILE_HEALTH);
  return data;
}

export function useProfileHealth() {
  return useQuery({
    queryKey: ["profile", "health"],
    queryFn: fetchProfileHealth,
    staleTime: 5 * 60 * 1000,
    retry: 1,
  });
}

export function useProfileTracks() {
  return useQuery({
    queryKey: ["profile", "tracks"],
    queryFn: fetchProfileTracks,
    staleTime: 5 * 60 * 1000,
    retry: 1,
  });
}
