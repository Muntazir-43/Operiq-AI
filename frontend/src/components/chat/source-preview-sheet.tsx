"use client";

import { FileText } from "lucide-react";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { Separator } from "@/components/ui/separator";
import type { Citation } from "@/types/domain";

interface SourcePreviewSheetProps {
  citation: Citation | null;
  onClose: () => void;
}

export function SourcePreviewSheet({
  citation,
  onClose,
}: SourcePreviewSheetProps) {
  return (
    <Sheet open={citation !== null} onOpenChange={(open) => !open && onClose()}>
      <SheetContent side="right" className="w-full sm:max-w-md">
        {citation && (
          <>
            <SheetHeader>
              <div className="flex items-center gap-2 pr-8">
                <span className="inline-flex shrink-0 items-center rounded border border-[#4F46E5]/30 bg-[#EEF2FF] px-1.5 py-0.5 font-mono text-xs font-semibold text-[#4F46E5]">
                  [{citation.index}]
                </span>
                <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                <SheetTitle className="min-w-0 truncate">
                  {citation.document_title}
                </SheetTitle>
              </div>
              <SheetDescription>
                {citation.page_or_section
                  ? `Reference location: ${citation.page_or_section}`
                  : "Retrieved source passage"}
              </SheetDescription>
            </SheetHeader>
            <Separator />
            <div className="flex-1 space-y-4 overflow-y-auto px-4 pb-6">
              <div>
                <p className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
                  Retrieved Excerpt
                </p>
                <blockquote className="mt-2 rounded-lg border border-border bg-background p-4 text-sm leading-relaxed text-foreground">
                  {citation.snippet}
                </blockquote>
              </div>
              <p className="text-xs leading-relaxed text-muted-foreground">
                Citation references are validated deterministically against retrieved
                document chunks. Always verify critical policy decisions against the
                full source document.
              </p>
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
