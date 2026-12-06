"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { Application, ApplicationInput, ApplicationList } from "@/types/applications";

export function useApplications() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["applications"],
    queryFn: () => api<ApplicationList>("/applications"),
    enabled: status === "authenticated",
  });
}

export function useReminders(days = 7) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["applications", "reminders", days],
    queryFn: () => api<Application[]>(`/applications/reminders?days=${days}`),
    enabled: status === "authenticated",
  });
}

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["applications"] });
    qc.invalidateQueries({ queryKey: ["recommendations"] });
  };
}

export function useCreateApplication() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (b: ApplicationInput) => api<Application>("/applications", { method: "POST", body: b }),
    onSuccess: invalidate,
  });
}

export function useUpdateApplication() {
  const qc = useQueryClient();
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, ...b }: ApplicationInput & { id: string }) =>
      api<Application>(`/applications/${id}`, { method: "PATCH", body: b }),
    // Move the card at once; the server's answer replaces it.
    onMutate: async ({ id, status }) => {
      if (!status) return;
      await qc.cancelQueries({ queryKey: ["applications"] });
      const prev = qc.getQueryData<ApplicationList>(["applications"]);
      if (prev)
        qc.setQueryData<ApplicationList>(["applications"], {
          ...prev,
          items: prev.items.map((a) => (a.id === id ? { ...a, status } : a)),
        });
      return { prev };
    },
    onError: (_e, _v, ctx) => ctx?.prev && qc.setQueryData(["applications"], ctx.prev),
    onSettled: invalidate,
  });
}

export function useDeleteApplication() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => api(`/applications/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });
}
