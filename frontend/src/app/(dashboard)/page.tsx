"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUp,
  ArrowUpRight,
  Loader2,
  MessageSquarePlus,
  RotateCcw,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { MessageBubble } from "@/components/chat/message-bubble";
import { SourcePreviewSheet } from "@/components/chat/source-preview-sheet";
import { BrandMark } from "@/components/common/brand-mark";
import { ErrorState } from "@/components/common/error-state";
import { ChatSkeleton } from "@/components/common/loading-skeletons";
import { RoleBadge } from "@/components/common/status-badge";
import { useAuth } from "@/components/providers/auth-context";
import { useConversations } from "@/components/providers/conversations-context";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import {
  ApiClientError,
  fetchConversationDetail,
  sendConversationMessage,
  startConversationWithMessage,
} from "@/lib/api";
import { ROLE_DEFINITIONS } from "@/lib/roles";
import type { ChatMessage, Citation } from "@/types/domain";

const SUGGESTED_QUESTIONS = [
  {
    category: "Leave Policy",
    question: "How many casual leave days are employees entitled to?",
  },
  {
    category: "Reimbursement",
    question: "What is the maximum business meal reimbursement per day?",
  },
  {
    category: "Workplace",
    question: "What are the company's standard working hours and hybrid schedule?",
  },
  {
    category: "Onboarding",
    question: "What is the onboarding process for new employees?",
  },
];

function AssistantWorkspaceContent() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlConvId = searchParams.get("c");

  const { user, refreshSession } = useAuth();
  const { setActiveConversationId, upsertConversation } = useConversations();

  const [loadedThread, setLoadedThread] = useState<{
    conversationId: string;
    title: string | null;
    messages: ChatMessage[];
    error: string | null;
  } | null>(null);

  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [pendingUserText, setPendingUserText] = useState<string | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const [selectedCitation, setSelectedCitation] = useState<Citation | null>(null);

  const sendingRef = useRef(false);
  const skipNextFetchRef = useRef<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const threadEndRef = useRef<HTMLDivElement>(null);

  const userRole = user?.role ?? "employee";
  const roleDef = ROLE_DEFINITIONS[userRole];

  const activeThread =
    urlConvId && loadedThread?.conversationId === urlConvId
      ? loadedThread
      : null;
  const conversationTitle = activeThread?.title ?? null;
  const messages = activeThread?.messages ?? [];
  const threadError = activeThread?.error ?? null;
  const loadingThread = Boolean(urlConvId && !activeThread);

  // Sync URL ?c=<id> into shared sidebar highlight (URL is the single source of truth)
  useEffect(() => {
    setActiveConversationId(urlConvId);
  }, [urlConvId, setActiveConversationId]);

  // Load persisted messages whenever URL ?c=<id> changes
  useEffect(() => {
    if (!urlConvId) {
      return;
    }

    // Avoid redundant refetch right after creating a brand-new conversation locally
    if (skipNextFetchRef.current === urlConvId) {
      skipNextFetchRef.current = null;
      return;
    }

    let active = true;
    async function loadThread(convId: string) {
      try {
        const detail = await fetchConversationDetail(convId);
        if (!active) return;
        setLoadedThread({
          conversationId: convId,
          title: detail.title,
          messages: detail.messages,
          error: null,
        });
        setSendError(null);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.status === 401) {
          toast.error("Your session expired. Please sign in again.");
          await refreshSession();
          return;
        }
        if (err instanceof ApiClientError && err.status === 404) {
          setLoadedThread({
            conversationId: convId,
            title: null,
            messages: [],
            error: "This conversation could not be found or is no longer available.",
          });
          return;
        }
        setLoadedThread({
          conversationId: convId,
          title: null,
          messages: [],
          error:
            err instanceof ApiClientError
              ? err.message
              : "Unable to load conversation messages.",
        });
      }
    }

    void loadThread(urlConvId);
    return () => {
      active = false;
    };
  }, [urlConvId, refreshSession]);

  // Listen for sidebar New Chat button
  useEffect(() => {
    function handleNewChatEvent() {
      setLoadedThread(null);
      setDraft("");
      setSendError(null);
      setPendingUserText(null);
      textareaRef.current?.focus();
    }

    window.addEventListener("nexus:new-chat", handleNewChatEvent);
    return () => window.removeEventListener("nexus:new-chat", handleNewChatEvent);
  }, []);

  // Scroll cleanly to newest message or pending reply
  useEffect(() => {
    if (messages.length > 0 || pendingUserText) {
      threadEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
    }
  }, [messages.length, pendingUserText]);

  const handleStartFreshChat = useCallback(() => {
    if (sendingRef.current) return;
    setActiveConversationId(null);
    setLoadedThread(null);
    setDraft("");
    setSendError(null);
    setPendingUserText(null);
    router.push("/");
    textareaRef.current?.focus();
  }, [router, setActiveConversationId]);

  const submitQuestion = useCallback(
    async (rawText: string) => {
      const cleaned = rawText.trim();
      if (!cleaned || sendingRef.current) return;

      sendingRef.current = true;
      setSending(true);
      setSendError(null);
      setPendingUserText(cleaned);

      try {
        const currentId = urlConvId;
        const response = currentId
          ? await sendConversationMessage(currentId, cleaned)
          : await startConversationWithMessage(cleaned);

        upsertConversation(response.conversation);
        setLoadedThread((prev) => {
          const prevMessages =
            prev && prev.conversationId === response.conversation.id
              ? prev.messages
              : [];
          return {
            conversationId: response.conversation.id,
            title: response.conversation.title,
            messages: [
              ...prevMessages,
              response.user_message,
              response.assistant_message,
            ],
            error: null,
          };
        });
        setDraft("");
        setPendingUserText(null);

        if (!currentId) {
          skipNextFetchRef.current = response.conversation.id;
          setActiveConversationId(response.conversation.id);
          router.replace(`/?c=${encodeURIComponent(response.conversation.id)}`);
        }
      } catch (err) {
        // Preserve user's prompt in composer and clear transient pending state
        setPendingUserText(null);
        setDraft(cleaned);

        if (err instanceof ApiClientError && err.status === 401) {
          toast.error("Your session expired. Please sign in again.");
          await refreshSession();
          return;
        }

        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Failed to generate a response. Your question has been preserved so you can retry.";
        setSendError(msg);
      } finally {
        sendingRef.current = false;
        setSending(false);
        textareaRef.current?.focus();
      }
    },
    [
      urlConvId,
      upsertConversation,
      setActiveConversationId,
      router,
      refreshSession,
    ]
  );

  function handleFormSubmit(event?: React.FormEvent<HTMLFormElement>) {
    event?.preventDefault();
    void submitQuestion(draft);
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      if (!sendingRef.current) {
        void submitQuestion(draft);
      }
    }
  }

  function handleSelectSuggestion(question: string) {
    if (sendingRef.current) return;
    setDraft(question);
    setSendError(null);
    textareaRef.current?.focus();
  }

  const showWelcome =
    !urlConvId &&
    messages.length === 0 &&
    !pendingUserText &&
    !loadingThread;

  return (
    <div className="flex min-h-full flex-1 flex-col">
      {/* Workspace Top Bar */}
      <header className="sticky top-0 z-10 flex h-14 shrink-0 items-center justify-between gap-3 border-b border-border bg-card px-4 sm:px-6">
        <div className="flex min-w-0 items-center gap-2.5">
          <h1 className="truncate text-sm font-semibold text-foreground">
            {conversationTitle ?? "AI Knowledge Assistant"}
          </h1>
          <span className="hidden text-border sm:inline" aria-hidden="true">
            /
          </span>
          <div className="hidden shrink-0 items-center gap-1.5 sm:flex">
            <ShieldCheck className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <span className="text-xs text-muted-foreground">Scope:</span>
            <RoleBadge role={userRole} />
          </div>
        </div>

        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={sending}
          onClick={handleStartFreshChat}
          className="shrink-0 gap-1.5"
        >
          <MessageSquarePlus className="size-3.5" aria-hidden="true" />
          <span className="hidden sm:inline">New Conversation</span>
          <span className="sm:hidden">New</span>
        </Button>
      </header>

      {/* Main Centered Assistant Canvas */}
      <div className="mx-auto flex w-full max-w-3xl flex-1 flex-col justify-between px-4 py-6 sm:px-6 sm:py-8">
        <div className="space-y-6">
          {loadingThread && <ChatSkeleton />}

          {!loadingThread && threadError && (
            <ErrorState
              title="Unable to open conversation"
              message={threadError}
              onRetry={handleStartFreshChat}
            />
          )}

          {/* Initial Welcome Screen */}
          {showWelcome && (
            <div className="space-y-8 pt-2 sm:pt-6">
              <section className="space-y-3">
                <div className="flex items-center gap-3">
                  <BrandMark size="lg" />
                  <div>
                    <p className="font-mono text-[11px] font-medium tracking-wide text-[#4F46E5] uppercase">
                      Grounded Organizational Knowledge
                    </p>
                    <h2 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
                      Ask Nexus AI about company knowledge
                    </h2>
                  </div>
                </div>
                <p className="max-w-2xl text-sm leading-relaxed text-muted-foreground">
                  Ask natural-language questions about internal policies, HR
                  procedures, and operational guides. Retrieval is filtered by your{" "}
                  <span className="font-medium text-foreground">{roleDef.label}</span>{" "}
                  access scope and cites verified source passages.
                </p>
              </section>

              <section aria-label="Suggested questions" className="space-y-2.5">
                <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
                  <Sparkles className="size-3.5 text-[#4F46E5]" aria-hidden="true" />
                  <span>Suggested questions</span>
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {SUGGESTED_QUESTIONS.map((item) => (
                    <button
                      key={item.question}
                      type="button"
                      disabled={sending}
                      onClick={() => handleSelectSuggestion(item.question)}
                      className="group flex flex-col items-start rounded-lg border border-border bg-card p-3.5 text-left shadow-2xs transition-colors hover:border-[#4F46E5]/40 hover:bg-[#EEF2FF]/35 focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:opacity-50"
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-medium text-[#4F46E5]">
                          {item.category}
                        </span>
                        <ArrowUpRight
                          className="size-3.5 text-muted-foreground opacity-60 transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[#4F46E5] group-hover:opacity-100"
                          aria-hidden="true"
                        />
                      </div>
                      <span className="mt-1.5 text-sm leading-snug text-foreground">
                        {item.question}
                      </span>
                    </button>
                  ))}
                </div>
              </section>
            </div>
          )}

          {/* Persisted Message Thread */}
          {!loadingThread && !threadError && (messages.length > 0 || pendingUserText) && (
            <section
              aria-label="Conversation messages"
              className="space-y-5 pb-2"
            >
              {messages.map((msg) => (
                <MessageBubble
                  key={msg.id}
                  message={msg}
                  onSelectCitation={setSelectedCitation}
                />
              ))}

              {/* Transient in-flight turn preview (removed if request fails) */}
              {pendingUserText && (
                <div className="space-y-4" aria-live="polite">
                  <div className="flex justify-end">
                    <div className="max-w-[85%] rounded-xl bg-[#0F172A] px-4 py-3 text-sm leading-relaxed text-white sm:max-w-[75%]">
                      <p className="whitespace-pre-wrap">{pendingUserText}</p>
                    </div>
                  </div>
                  <div className="flex items-start gap-3">
                    <BrandMark size="sm" className="mt-0.5" />
                    <div className="flex flex-1 items-start gap-2.5 rounded-xl border border-border bg-card px-4 py-3.5 text-sm text-muted-foreground shadow-2xs">
                      <Loader2
                        className="mt-0.5 size-4 shrink-0 animate-spin text-[#4F46E5]"
                        aria-hidden="true"
                      />
                      <div className="space-y-0.5">
                        <p className="text-foreground">
                          Searching authorized documents and generating a grounded answer...
                        </p>
                        <p className="text-xs text-muted-foreground">
                          The very first query after a fresh install may take a minute while the local embedding model initializes.
                        </p>
                      </div>
                    </div>
                  </div>
                </div>
              )}
              <div ref={threadEndRef} />
            </section>
          )}

          {/* Error Recovery Banner (user's prompt stays preserved in composer) */}
          {sendError && (
            <ErrorState
              title="Could not generate response"
              message={sendError}
              onRetry={() => void submitQuestion(draft)}
            />
          )}
        </div>

        {/* Bottom Sticky Prompt Composer */}
        <form
          onSubmit={handleFormSubmit}
          className="sticky bottom-0 mt-6 bg-background/95 pt-3 pb-1 backdrop-blur-xs"
        >
          <div className="rounded-xl border border-border bg-card shadow-xs transition-colors focus-within:border-[#4F46E5] focus-within:ring-2 focus-within:ring-[#4F46E5]/15">
            <Textarea
              ref={textareaRef}
              value={draft}
              disabled={sending}
              onChange={(e) => {
                setDraft(e.target.value);
                if (sendError) setSendError(null);
              }}
              onKeyDown={handleKeyDown}
              rows={3}
              aria-label="Ask Nexus AI a question"
              placeholder={
                messages.length > 0
                  ? "Ask a follow-up question..."
                  : "Ask a question about company policies, leave, reimbursements, or onboarding..."
              }
              className="min-h-[80px] resize-none border-0 bg-transparent px-4 pt-3.5 pb-2 text-sm shadow-none focus-visible:ring-0 disabled:opacity-60"
            />
            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/70 px-3 py-2">
              <div className="flex items-center gap-3 text-[11px] text-muted-foreground">
                <span>Press Enter to send · Shift+Enter for new line</span>
                {draft.length > 0 && (
                  <span className="font-mono">{draft.length} chars</span>
                )}
              </div>

              <div className="flex items-center gap-1.5">
                {draft.length > 0 && !sending && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setDraft("");
                      setSendError(null);
                      textareaRef.current?.focus();
                    }}
                    className="text-muted-foreground"
                  >
                    <RotateCcw className="size-3.5" aria-hidden="true" />
                    Clear
                  </Button>
                )}
                <Button
                  type="submit"
                  size="sm"
                  disabled={!draft.trim() || sending}
                  className="gap-1.5 bg-[#4F46E5] text-white hover:bg-[#4338CA]"
                >
                  {sending ? (
                    <>
                      <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                      <span>Sending...</span>
                    </>
                  ) : (
                    <>
                      <span>Send</span>
                      <ArrowUp className="size-3.5" aria-hidden="true" />
                    </>
                  )}
                </Button>
              </div>
            </div>
          </div>
          <p className="mt-2 text-center text-[11px] text-muted-foreground">
            Nexus AI answers strictly from authorized organizational documents and
            abstains when evidence is insufficient.
          </p>
        </form>
      </div>

      {/* Verified Source Citation Preview Drawer */}
      <SourcePreviewSheet
        citation={selectedCitation}
        onClose={() => setSelectedCitation(null)}
      />
    </div>
  );
}

export default function AssistantWorkspacePage() {
  return (
    <Suspense
      fallback={
        <div className="mx-auto w-full max-w-3xl p-6">
          <ChatSkeleton />
        </div>
      }
    >
      <AssistantWorkspaceContent />
    </Suspense>
  );
}
