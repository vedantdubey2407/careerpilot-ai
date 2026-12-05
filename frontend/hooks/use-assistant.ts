"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/lib/api/client";
import { useSystemStatus } from "@/hooks/use-profile";
import { useAuth } from "@/lib/auth";
import type { Conversation, ConversationDetail } from "@/types/assistant";

export function useConversations() {
  const { status } = useAuth();
  return useQuery({
    queryKey: ["conversations"],
    queryFn: () => api<Conversation[]>("/career/conversations"),
    enabled: status === "authenticated",
  });
}

export function useConversation(id: string | null) {
  return useQuery({
    queryKey: ["conversation", id],
    queryFn: () => api<ConversationDetail>(`/career/conversations/${id}`),
    enabled: !!id,
  });
}

export function useDeleteConversation() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api(`/career/conversations/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["conversations"] }),
  });
}

/** Whether the server has an AI provider configured (the assistant needs one). */
export function useAssistantAvailable() {
  const status = useSystemStatus();
  return { ...status, data: status.data ? status.data.integrations.llm.configured : undefined };
}
