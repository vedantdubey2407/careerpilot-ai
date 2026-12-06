"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import type { CareerDocument, DocKindInfo, GenerateInput } from "@/types/documents";

export function useDocKinds() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["documents", "kinds"],
    queryFn: () => api<DocKindInfo[]>("/documents/kinds"),
    enabled: status === "authenticated",
    staleTime: Infinity,
  });
}

export function useDocuments() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["documents", "list"],
    queryFn: () => api<CareerDocument[]>("/documents"),
    enabled: status === "authenticated",
  });
}

function usePut() {
  const qc = useQueryClient();
  return (d: CareerDocument) =>
    qc.setQueryData<CareerDocument[]>(["documents", "list"], (old) =>
      old?.some((x) => x.id === d.id) ? old.map((x) => (x.id === d.id ? d : x)) : [d, ...(old ?? [])],
    );
}

export function useGenerateDocument() {
  const put = usePut();
  return useMutation({
    mutationFn: (b: GenerateInput) => api<CareerDocument>("/documents/generate", { method: "POST", body: b }),
    onSuccess: put,
  });
}

export function useUpdateDocument() {
  const put = usePut();
  return useMutation({
    mutationFn: ({ id, ...b }: { id: string; title?: string; content?: string }) =>
      api<CareerDocument>(`/documents/${id}`, { method: "PATCH", body: b }),
    onSuccess: put,
  });
}

export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api(`/documents/${id}`, { method: "DELETE" }),
    onSuccess: (_d, id) =>
      qc.setQueryData<CareerDocument[]>(["documents", "list"], (old) => (old ?? []).filter((x) => x.id !== id)),
  });
}
