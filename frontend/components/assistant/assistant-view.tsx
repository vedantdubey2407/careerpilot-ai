"use client";

import * as React from "react";
import Link from "next/link";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowUp, Brain, Loader2, Plus, Trash2 } from "lucide-react";
import { toast } from "sonner";

import { Answer } from "@/components/assistant/answer";
import { ApprovalCard, ResultCard } from "@/components/assistant/cards";
import { type AgentStep, WorkLog } from "@/components/assistant/work-log";
import { PageHeader } from "@/components/layout/app-shell";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useAssistantAvailable, useConversation, useConversations, useDeleteConversation } from "@/hooks/use-assistant";
import { useProfile } from "@/hooks/use-profile";
import { ApiError, streamEvents } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import type { AnswerMeta, Approval, ChatEvent, SavedMemoryNote, StoredMessage } from "@/types/assistant";

interface UiMessage {
  id: string;
  role: "user" | "assistant";
  text: string;
  state: "streaming" | "done" | "error" | "approval";
  steps: AgentStep[];
  status?: string;
  meta?: AnswerMeta;
  approval?: Approval | null;
  resolved?: string;
  memories?: SavedMemoryNote[];
}

const STARTERS = [
  "Find Python internships in Bengaluru and explain the skills I'm missing",
  "What are my best job matches, and why?",
  "Review my resume and tell me what to fix first",
  "Prepare interview questions for my top match",
];

function fromStored(m: StoredMessage): UiMessage {
  const pending = m.meta.pending_approval;
  return {
    id: m.id,
    role: m.role === "user" ? "user" : "assistant",
    text: m.content,
    state: pending ? "approval" : "done",
    steps: [],
    meta: m.meta.cards ? (m.meta as AnswerMeta) : undefined,
    approval: pending ?? (m.meta.resolved ? null : undefined),
    resolved: m.meta.resolved,
    memories: m.meta.memories_saved,
  };
}

export function AssistantView() {
  const qc = useQueryClient();
  const available = useAssistantAvailable();
  const profile = useProfile();
  const conversations = useConversations();
  const del = useDeleteConversation();
  const [activeId, setActiveId] = React.useState<string | null>(null);
  const detail = useConversation(activeId);
  const [messages, setMessages] = React.useState<UiMessage[]>([]);
  const [draft, setDraft] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const abort = React.useRef<AbortController | null>(null);
  const loadedFor = React.useRef<string | null>(null);
  const endRef = React.useRef<HTMLDivElement>(null);

  // Load a conversation's stored messages when one is opened (not when we just created it while streaming).
  React.useEffect(() => {
    if (activeId && detail.data && loadedFor.current !== activeId) {
      loadedFor.current = activeId;
      setMessages(detail.data.messages.map(fromStored));
    }
  }, [activeId, detail.data]);

  React.useEffect(() => {
    endRef.current?.scrollIntoView({ block: "end", behavior: "smooth" });
  }, [messages]);

  const update = (id: string, fn: (m: UiMessage) => UiMessage) =>
    setMessages((ms) => ms.map((m) => (m.id === id ? fn(m) : m)));

  const handle = (id: string) => (e: ChatEvent) => {
    switch (e.type) {
      case "conversation":
        loadedFor.current = e.id;
        setActiveId(e.id);
        if (e.new) qc.invalidateQueries({ queryKey: ["conversations"] });
        break;
      case "plan":
        update(id, (m) => ({
          ...m,
          steps: e.agents.map((a) => ({ agent: a.name, label: a.label, state: "waiting", tools: [] })),
        }));
        break;
      case "status":
        update(id, (m) => ({
          ...m,
          status: e.text,
          steps: m.steps.map((s) =>
            s.agent === e.agent
              ? { ...s, state: e.error ? "failed" : "working" }
              : s.state === "working" && e.agent
                ? { ...s, state: "done" }
                : s,
          ),
        }));
        break;
      case "tool":
        update(id, (m) => ({
          ...m,
          steps: m.steps.map((s) => {
            if (s.agent !== e.agent) return s;
            const existing = s.tools.find((t) => t.id === e.id);
            const state = e.status === "start" ? "running" : e.status === "end" ? "done" : "failed";
            const tools = existing
              ? s.tools.map((t) => (t.id === e.id ? { ...t, state, summary: e.summary } : t))
              : [...s.tools, { id: e.id, name: e.tool, state, summary: e.summary }];
            return { ...s, state: "working", tools } as AgentStep;
          }),
        }));
        break;
      case "token":
        update(id, (m) => ({
          ...m,
          text: m.text + e.text,
          steps: m.steps.map((s) => (s.state === "working" ? { ...s, state: "done" } : s)),
        }));
        break;
      case "memory":
        update(id, (m) => ({ ...m, memories: e.items }));
        qc.invalidateQueries({ queryKey: ["memory"] });
        qc.invalidateQueries({ queryKey: ["recommendations"] });
        break;
      case "approval":
        update(id, (m) => ({
          ...m,
          state: "approval",
          approval: { action: e.action, summary: e.summary, job: e.job, status: e.status },
          text: "",
        }));
        break;
      case "done": {
        const meta: AnswerMeta = {
          agents: e.agents,
          routed_by: e.routed_by,
          cards: e.cards,
          sources: e.sources,
          citations: e.citations,
          memories_saved: e.memories_saved,
          failed_agents: e.failed_agents,
          degraded: e.degraded,
          next_steps: e.next_steps,
        };
        const answer = e.answer;
        update(id, (m) => ({
          ...m,
          state: "done",
          text: answer,
          meta,
          steps: m.steps.map((s) =>
            meta.failed_agents.includes(s.agent)
              ? { ...s, state: "failed" }
              : s.state === "failed"
                ? s
                : { ...s, state: "done" },
          ),
        }));
        qc.invalidateQueries({ queryKey: ["conversations"] });
        if (meta.cards.some((c) => c.type === "action" && c.done))
          qc.invalidateQueries({ queryKey: ["recommendations"] });
        break;
      }
      case "error":
        update(id, (m) => ({ ...m, state: "error", text: m.text || e.message, status: undefined }));
        break;
    }
  };

  const run = async (path: string, body: unknown, placeholderId: string) => {
    setBusy(true);
    abort.current = new AbortController();
    try {
      await streamEvents<ChatEvent>(path, body, handle(placeholderId), abort.current.signal);
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        update(placeholderId, (m) => ({ ...m, state: "error", text: m.text || "Stopped." }));
      } else {
        const msg = err instanceof ApiError ? err.message : "Something went wrong. Try again.";
        update(placeholderId, (m) => ({ ...m, state: "error", text: msg }));
      }
    } finally {
      setBusy(false);
      abort.current = null;
      setMessages((ms) =>
        ms.map((m) => (m.id === placeholderId && m.state === "streaming" ? { ...m, state: "done" } : m)),
      );
    }
  };

  const send = async (text: string) => {
    const message = text.trim();
    if (!message || busy) return;
    setDraft("");
    const pid = `pending-${Date.now()}`;
    setMessages((ms) => [
      ...ms,
      { id: `u-${Date.now()}`, role: "user", text: message, state: "done", steps: [] },
      { id: pid, role: "assistant", text: "", state: "streaming", steps: [], status: "Planning" },
    ]);
    await run("/career/chat", { message, conversation_id: activeId ?? undefined }, pid);
  };

  const decide = async (msgId: string, approved: boolean) => {
    if (!activeId) return;
    update(msgId, (m) => ({ ...m, state: "done", resolved: approved ? "approved" : "declined" }));
    const pid = `pending-${Date.now()}`;
    setMessages((ms) => [
      ...ms,
      { id: pid, role: "assistant", text: "", state: "streaming", steps: [], status: "Continuing" },
    ]);
    await run(`/career/chat/${activeId}/approve`, { approved }, pid);
  };

  const newChat = () => {
    abort.current?.abort();
    loadedFor.current = null;
    setActiveId(null);
    setMessages([]);
  };

  const pendingApproval = messages.some((m) => m.state === "approval");
  const disabled = available.data === false;

  return (
    <>
      <PageHeader
        title="Assistant"
        description="Ask about jobs, your resume, skills or interviews. Answers cite your own documents and say when something isn't there."
      />
      <div className="grid min-h-[calc(100dvh-12rem)] lg:grid-cols-[16rem_minmax(0,1fr)]">
        <aside className="hidden border-r px-4 py-6 lg:block" aria-label="Conversations">
          <Button variant="outline" size="sm" className="w-full" onClick={newChat}>
            <Plus aria-hidden /> New conversation
          </Button>
          <ul className="mt-4 space-y-0.5 text-sm">
            {conversations.isPending ? (
              <Skeleton className="h-8" />
            ) : (
              conversations.data?.map((c) => (
                <li key={c.id} className="group flex items-center">
                  <button
                    type="button"
                    onClick={() => {
                      loadedFor.current = null;
                      setActiveId(c.id);
                    }}
                    className={cn(
                      "min-w-0 flex-1 truncate rounded-md px-2 py-1.5 text-left hover:bg-muted",
                      c.id === activeId && "bg-muted font-medium",
                    )}
                    aria-current={c.id === activeId ? "true" : undefined}
                  >
                    {c.title || "Untitled"}
                  </button>
                  <button
                    type="button"
                    aria-label={`Delete conversation ${c.title ?? ""}`}
                    className="p-1 text-muted-foreground opacity-0 group-hover:opacity-100 focus:opacity-100 hover:text-rust"
                    onClick={() =>
                      del.mutate(c.id, {
                        onSuccess: () => {
                          if (c.id === activeId) newChat();
                          toast("Conversation deleted");
                        },
                      })
                    }
                  >
                    <Trash2 className="size-3.5" aria-hidden />
                  </button>
                </li>
              ))
            )}
          </ul>
        </aside>

        <section className="flex min-w-0 flex-col px-6 py-6 lg:px-10" aria-label="Conversation">
          <div className="mb-6 flex items-center gap-2 lg:hidden">
            <label htmlFor="conversation-pick" className="sr-only">
              Conversation
            </label>
            <select
              id="conversation-pick"
              value={activeId ?? ""}
              onChange={(e) => {
                if (!e.target.value) return newChat();
                loadedFor.current = null;
                setActiveId(e.target.value);
              }}
              className="h-9 min-w-0 flex-1 rounded-md border bg-background px-2 text-sm"
            >
              <option value="">New conversation</option>
              {conversations.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title || "Untitled"}
                </option>
              ))}
            </select>
            <Button variant="outline" size="icon" onClick={newChat} aria-label="New conversation">
              <Plus aria-hidden />
            </Button>
          </div>
          <div className="flex-1 space-y-8">
            {disabled && (
              <div className="max-w-2xl rounded-lg border border-signal/60 bg-signal/10 p-5" role="status">
                <p className="font-medium">The assistant isn&apos;t set up on this server.</p>
                <p className="mt-1 text-sm text-muted-foreground">
                  It needs an AI provider (LLM_PROVIDER, LLM_API_KEY and LLM_MODEL). Everything else in CareerPilot
                  works without one.
                </p>
              </div>
            )}
            {messages.length === 0 && !disabled && (
              <div className="max-w-2xl">
                <h2 className="text-2xl font-semibold">What do you want to work on?</h2>
                <p className="mt-1 text-muted-foreground">
                  CareerPilot sends your question to the specialists it needs (job search, matching, skills, resume,
                  interviews) and shows what each one did.
                </p>
                <div className="mt-5 grid gap-2 sm:grid-cols-2">
                  {STARTERS.map((s) => (
                    <button
                      key={s}
                      type="button"
                      onClick={() => send(s)}
                      className="rounded-md border px-3 py-2.5 text-left text-sm hover:border-primary hover:bg-primary/5"
                    >
                      {s}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {messages.map((m) =>
              m.role === "user" ? (
                <div key={m.id} className="flex justify-end">
                  <p className="max-w-[60ch] rounded-lg bg-muted px-4 py-2.5 whitespace-pre-wrap">{m.text}</p>
                </div>
              ) : (
                <article key={m.id} className="max-w-3xl" aria-busy={m.state === "streaming"}>
                  <WorkLog steps={m.steps} status={m.status} finished={m.state !== "streaming"} />
                  {m.state === "approval" && m.approval ? (
                    <ApprovalCard approval={m.approval} busy={busy} onDecide={(ok) => decide(m.id, ok)} />
                  ) : m.resolved && !m.meta ? (
                    <p className="text-sm text-muted-foreground">
                      {m.text} <span className="italic">({m.resolved})</span>
                    </p>
                  ) : m.state === "error" ? (
                    <p role="alert" className="text-rust">
                      {m.text}
                    </p>
                  ) : (
                    m.text && (
                      <Answer
                        text={m.text}
                        sources={m.meta?.sources ?? []}
                        citations={m.meta?.citations ?? []}
                        messageId={m.id}
                        streaming={m.state === "streaming"}
                      />
                    )
                  )}
                  {m.meta && m.meta.cards.length > 0 && (
                    <div className="mt-4 grid gap-3">
                      {m.meta.cards.map((c, i) => (
                        <ResultCard key={i} card={c} />
                      ))}
                    </div>
                  )}
                  {m.memories && m.memories.length > 0 && (
                    <p className="mt-3 flex items-center gap-2 text-sm text-muted-foreground">
                      <Brain className="size-4" aria-hidden />
                      Remembered: {m.memories.map((x) => x.value).join("; ")}.{" "}
                      <Link href="/memory" className="text-primary hover:underline">
                        Review or undo
                      </Link>
                    </p>
                  )}
                  {m.meta && m.meta.next_steps.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-2">
                      {m.meta.next_steps.map((n) => (
                        <Button key={n.href + n.label} asChild size="sm" variant="outline">
                          <Link href={n.href}>{n.label}</Link>
                        </Button>
                      ))}
                    </div>
                  )}
                </article>
              ),
            )}
            <div ref={endRef} />
          </div>

          <form
            className="sticky bottom-0 mt-6 bg-background pt-3 pb-2"
            onSubmit={(e) => {
              e.preventDefault();
              send(draft);
            }}
          >
            <div className="flex items-end gap-2 rounded-lg border bg-card p-2 focus-within:ring-2 focus-within:ring-ring">
              <label htmlFor="assistant-input" className="sr-only">
                Message
              </label>
              <Textarea
                id="assistant-input"
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    send(draft);
                  }
                }}
                placeholder={
                  pendingApproval ? "Approve or decline the action above first" : "Ask about jobs, skills, your resume…"
                }
                disabled={disabled || busy || pendingApproval}
                rows={1}
                maxLength={4000}
                className="max-h-40 min-h-10 resize-none border-0 shadow-none focus-visible:ring-0"
              />
              {busy ? (
                <Button
                  type="button"
                  size="icon"
                  variant="outline"
                  onClick={() => abort.current?.abort()}
                  aria-label="Stop"
                >
                  <Loader2 className="animate-spin" aria-hidden />
                </Button>
              ) : (
                <Button
                  type="submit"
                  size="icon"
                  disabled={disabled || !draft.trim() || pendingApproval}
                  aria-label="Send"
                >
                  <ArrowUp aria-hidden />
                </Button>
              )}
            </div>
            <p className="mt-1.5 text-xs text-muted-foreground">
              Memory is {profile.data?.profile.memory_consent ? "on" : "off"}.{" "}
              <Link href="/memory" className="text-primary hover:underline">
                Manage what CareerPilot remembers
              </Link>
            </p>
          </form>
        </section>
      </div>
    </>
  );
}
