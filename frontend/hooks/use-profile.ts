"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { PreferencesUpdate, ProfileResponse, ProfileUpdate, SkillEntry, SystemStatus } from "@/types/api";

export const profileKey = ["profile"] as const;

export function useProfile() {
  const { status } = useAuth();
  return useQuery({
    queryKey: profileKey,
    queryFn: () => api<ProfileResponse>("/profile"),
    enabled: status === "authenticated",
  });
}

export function useUpdateProfile() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: ProfileUpdate) => api<ProfileResponse>("/profile", { method: "PATCH", body }),
    onSuccess: (data) => qc.setQueryData(profileKey, data),
  });
}

export function useUpdatePreferences() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: PreferencesUpdate) => api<ProfileResponse>("/profile/preferences", { method: "PATCH", body }),
    onSuccess: (data) => qc.setQueryData(profileKey, data),
  });
}

export function useSkills() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["profile", "skills"],
    queryFn: () => api<SkillEntry[]>("/profile/skills"),
    enabled: status === "authenticated",
  });
}

export function useSystemStatus() {
  return useQuery({
    queryKey: ["system-status"],
    queryFn: () => api<SystemStatus>("/system/status", { auth: false }),
    staleTime: 5 * 60_000,
  });
}
