"use client";

import { FileText } from "lucide-react";
import type { Citation } from "@/types/domain";
import { cn } from "@/lib/utils";

interface CitationChipProps {
  citation: Citation;
  onSelect: (citation: Citation) => void;
  className?: string;
}

export function CitationChip({
  citation,
  onSelect,
  className,
}: CitationChipProps) {
  return (
    <button
      type="button"
      onClick={() => onSelect(citation)}
      className={cn(
        "inline-flex max-w-full items-center gap-1.5 rounded-md border border-border bg-background px-2.5 py-1 text-left text-xs text-foreground transition-colors hover:border-[#4F46E5]/40 hover:bg-[#EEF2FF]/60 focus-visible:ring-2 focus-visible:ring-[#4F46E5] focus-visible:outline-none",
        className
      )}
      aria-label={`Inspect source ${citation.index}: ${citation.document_title}`}
    >
      <span className="shrink-0 font-mono text-[11px] font-semibold text-[#4F46E5]">
        [{citation.index}]
      </span>
      <FileText className="size-3 shrink-0 text-muted-foreground" aria-hidden="true" />
      <span className="min-w-0 max-w-[160px] truncate font-medium sm:max-w-[220px]">
        {citation.document_title}
      </span>
      {citation.page_or_section && (
        <span className="shrink-0 whitespace-nowrap font-mono text-[11px] text-muted-foreground">
          · {citation.page_or_section}
        </span>
      )}
    </button>
  );
}
