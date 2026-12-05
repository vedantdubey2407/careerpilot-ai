"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { Memory, MemoryList } from "@/types/memory";

export function useMemory(includeHistory: boolean) {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["memory", includeHistory],
    queryFn: () => api<MemoryList>(`/memory${includeHistory ? "?include_history=true" : ""}`),
    enabled: status === "authenticated",
  });
}

function useInvalidate() {
  const qc = useQueryClient();
  return () => {
    qc.invalidateQueries({ queryKey: ["memory"] });
    qc.invalidateQueries({ queryKey: ["recommendations"] });
  };
}

export function useEditMemory() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: ({ id, value, items }: { id: string; value: string; items?: string[] }) =>
      api<Memory>(`/memory/${id}`, { method: "PATCH", body: { value, items } }),
    onSuccess: invalidate,
  });
}

export function useForgetMemory() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: (id: string) => api(`/memory/${id}`, { method: "DELETE" }),
    onSuccess: invalidate,
  });
}

export function useForgetAll() {
  const invalidate = useInvalidate();
  return useMutation({ mutationFn: () => api("/memory", { method: "DELETE" }), onSuccess: invalidate });
}
