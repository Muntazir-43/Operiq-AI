import { Info } from "lucide-react";
import { cn } from "@/lib/utils";

interface PhaseNoticeProps {
  label: string;
  description: string;
  className?: string;
}

export function PhaseNotice({
  label,
  description,
  className,
}: PhaseNoticeProps) {
  return (
    <div
      className={cn(
        "flex items-start gap-2.5 rounded-lg border border-border bg-card px-4 py-3 text-xs text-muted-foreground",
        className
      )}
    >
      <Info
        className="mt-0.5 size-4 shrink-0 text-[#4F46E5]"
        aria-hidden="true"
      />
      <p className="leading-relaxed">
        <span className="font-mono font-medium text-foreground">{label}</span>
        {" — "}
        {description}
      </p>
    </div>
  );
}
