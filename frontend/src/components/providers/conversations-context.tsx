"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { toast } from "sonner";
import { useAuth } from "@/components/providers/auth-context";
import {
  ApiClientError,
  deleteConversationById,
  fetchConversations,
} from "@/lib/api";
import type { ConversationSummary } from "@/types/domain";

interface ConversationsContextValue {
  conversations: ConversationSummary[];
  loadingList: boolean;
  listError: string | null;
  activeConversationId: string | null;
  setActiveConversationId: (id: string | null) => void;
  upsertConversation: (conv: ConversationSummary) => void;
  removeConversation: (id: string) => Promise<void>;
  refreshConversations: () => Promise<void>;
}

const ConversationsContext = createContext<ConversationsContextValue | null>(null);

export function ConversationsProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  const { user, refreshSession } = useAuth();
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    null
  );

  const userId = user?.id ?? null;

  const refreshConversations = useCallback(async () => {
    if (!userId) {
      setConversations([]);
      setActiveConversationId(null);
      setLoadingList(false);
      return;
    }
    setLoadingList(true);
    setListError(null);
    try {
      const res = await fetchConversations();
      setConversations(res.items);
    } catch (err) {
      if (err instanceof ApiClientError && err.status === 401) {
        await refreshSession();
        return;
      }
      setListError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to load conversation history."
      );
    } finally {
      setLoadingList(false);
    }
  }, [userId, refreshSession]);

  useEffect(() => {
    let active = true;
    async function load() {
      if (!userId) {
        setConversations([]);
        setActiveConversationId(null);
        setLoadingList(false);
        return;
      }
      setLoadingList(true);
      setListError(null);
      try {
        const res = await fetchConversations();
        if (!active) return;
        setConversations(res.items);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiClientError && err.status === 401) {
          await refreshSession();
          return;
        }
        setListError(
          err instanceof ApiClientError
            ? err.message
            : "Unable to load conversation history."
        );
      } finally {
        if (active) setLoadingList(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [userId, refreshSession]);

  const upsertConversation = useCallback((conv: ConversationSummary) => {
    setConversations((prev) => {
      const without = prev.filter((item) => item.id !== conv.id);
      return [conv, ...without];
    });
  }, []);

  const removeConversation = useCallback(
    async (id: string) => {
      try {
        await deleteConversationById(id);
        setConversations((prev) => prev.filter((item) => item.id !== id));
        setActiveConversationId((prev) => (prev === id ? null : prev));
        toast.success("Conversation deleted");
      } catch (err) {
        if (err instanceof ApiClientError && err.status === 401) {
          toast.error("Your session expired. Please sign in again.");
          await refreshSession();
          return;
        }
        toast.error(
          err instanceof ApiClientError
            ? err.message
            : "Unable to delete conversation."
        );
        throw err;
      }
    },
    [refreshSession]
  );

  const value = useMemo<ConversationsContextValue>(
    () => ({
      conversations,
      loadingList,
      listError,
      activeConversationId,
      setActiveConversationId,
      upsertConversation,
      removeConversation,
      refreshConversations,
    }),
    [
      conversations,
      loadingList,
      listError,
      activeConversationId,
      upsertConversation,
      removeConversation,
      refreshConversations,
    ]
  );

  return (
    <ConversationsContext.Provider value={value}>
      {children}
    </ConversationsContext.Provider>
  );
}

export function useConversations(): ConversationsContextValue {
  const ctx = useContext(ConversationsContext);
  if (!ctx) {
    throw new Error("useConversations must be used within ConversationsProvider");
  }
  return ctx;
}
