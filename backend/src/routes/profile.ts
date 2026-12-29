import type { Request, Response } from "express";
import { getProfileHealth, getPublicProfileSnapshot, getTracksOrdered, loadProfileBundle } from "../profile/loader.ts";

export function getPublicProfileHandler(_req: Request, res: Response): void {
  try {
    res.status(200).json(getPublicProfileSnapshot());
  } catch (err) {
    console.error("[profile] Failed to load public profile:", err);
    res.status(500).json({ error: "Failed to load public profile." });
  }
}

export function getProfileTracksHandler(_req: Request, res: Response): void {
  try {
    const bundle = loadProfileBundle();
    res.status(200).json({
      tracks: getTracksOrdered(bundle).map((t) => ({
        id: t.id,
        display_name: t.display_name,
        priority: t.priority,
        is_fallback: t.id === bundle.tracks.fallback_track,
      })),
      fallback_track: bundle.tracks.fallback_track,
      profile_hash: bundle.profileHash,
    });
  } catch (err) {
    console.error("[profile] Failed to load profile tracks:", err);
    res.status(500).json({ error: "Failed to load profile tracks." });
  }
}

export function getProfileHealthHandler(_req: Request, res: Response): void {
  try {
    res.status(200).json(getProfileHealth());
  } catch (err) {
    console.error("[profile] Failed to check profile health:", err);
    res.status(500).json({ error: "Failed to check profile health." });
  }
}
