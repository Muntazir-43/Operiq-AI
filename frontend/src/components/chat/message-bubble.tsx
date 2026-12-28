"use client";

import { useState } from "react";
import Link from "next/link";
import { AlertTriangle, Check, Copy, Ticket } from "lucide-react";
import { toast } from "sonner";
import { BrandMark } from "@/components/common/brand-mark";
import { CitationChip } from "@/components/chat/citation-chip";
import { Button } from "@/components/ui/button";
import type { AgentTicketReference, ChatMessage, Citation } from "@/types/domain";
import { cn } from "@/lib/utils";

interface MessageBubbleProps {
  message: ChatMessage;
  onSelectCitation?: (citation: Citation) => void;
  ticketReferences?: AgentTicketReference[];
}

function formatMessageTime(iso?: string): string | null {
  if (!iso) return null;
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
}

export function MessageBubble({
  message,
  onSelectCitation,
  ticketReferences = [],
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      toast.success("Response copied to clipboard");
      setTimeout(() => setCopied(false), 1800);
    } catch {
      toast.error("Unable to copy response");
    }
  }

  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[88%] rounded-xl bg-[#0F172A] px-4 py-3 text-sm leading-relaxed break-words text-white shadow-2xs sm:max-w-[75%]">
          <p className="whitespace-pre-wrap">{message.content}</p>
        </div>
      </div>
    );
  }

  const citations = message.citations_json ?? message.citations ?? [];
  const timeLabel = formatMessageTime(message.created_at);

  return (
    <article className="flex items-start gap-3">
      <BrandMark size="sm" className="mt-0.5 shrink-0" />
      <div
        className={cn(
          "min-w-0 flex-1 rounded-xl border border-border bg-card p-4 shadow-2xs sm:p-5",
          message.abstained && "border-amber-200 bg-amber-50/40"
        )}
      >
        <div className="flex items-center justify-between gap-2 pb-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold text-foreground">Operiq AI</span>
            {timeLabel && (
              <span className="font-mono text-[11px] text-muted-foreground tabular-nums">
                {timeLabel}
              </span>
            )}
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={handleCopy}
            aria-label="Copy AI response"
            className="h-7 gap-1.5 px-2 text-xs text-muted-foreground hover:text-foreground"
          >
            {copied ? (
              <>
                <Check className="size-3.5 text-emerald-600" aria-hidden="true" />
                Copied
              </>
            ) : (
              <>
                <Copy className="size-3.5" aria-hidden="true" />
                Copy
              </>
            )}
          </Button>
        </div>

        {message.abstained && (
          <div className="mb-3 flex items-center gap-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
            <AlertTriangle className="size-3.5 shrink-0 text-amber-600" aria-hidden="true" />
            <span>
              Insufficient authorized evidence was found to answer this question directly.
            </span>
          </div>
        )}

        <div className="text-sm leading-relaxed break-words whitespace-pre-wrap text-foreground">
          {message.content}
        </div>

        {citations.length > 0 && onSelectCitation && (
          <div className="mt-4 border-t border-border pt-3">
            <p className="mb-2 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
              Sources ({citations.length})
            </p>
            <div className="flex flex-wrap gap-2">
              {citations.map((citation) => (
                <CitationChip
                  key={`${citation.document_id}-${citation.index}`}
                  citation={citation}
                  onSelect={onSelectCitation}
                />
              ))}
            </div>
          </div>
        )}
        {ticketReferences.length > 0 && (
          <div className="mt-4 border-t border-border pt-3">
            <p className="mb-2 text-[11px] font-medium tracking-wide text-muted-foreground uppercase">
              Support tickets ({ticketReferences.length})
            </p>
            <div className="flex flex-wrap gap-2">
              {ticketReferences.map((reference) => (
                <Link
                  key={reference.index}
                  href={`/tickets?ticket=${encodeURIComponent(reference.ticket_id)}`}
                  title={reference.title}
                  className="inline-flex items-center gap-1.5 rounded-md border border-border bg-muted px-2 py-1 text-xs text-foreground hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring"
                >
                  <Ticket className="size-3.5" aria-hidden="true" />
                  [T{reference.index}] {reference.ticket_key}
                </Link>
              ))}
            </div>
          </div>
        )}
      </div>
    </article>
  );
}
