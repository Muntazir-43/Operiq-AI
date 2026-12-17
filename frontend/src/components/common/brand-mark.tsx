import { cn } from "@/lib/utils";

interface BrandMarkProps {
  className?: string;
  size?: "sm" | "md" | "lg";
}

const SIZE_CLASSES = {
  sm: "size-7 rounded-md",
  md: "size-8 rounded-lg",
  lg: "size-10 rounded-xl",
};

export function BrandMark({ className, size = "md" }: BrandMarkProps) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        "inline-flex shrink-0 items-center justify-center bg-[#4F46E5] text-white shadow-xs",
        SIZE_CLASSES[size],
        className
      )}
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        className="size-[58%]"
        stroke="currentColor"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        <path d="M6 18V6l12 12V6" />
        <circle cx="6" cy="6" r="1.25" fill="currentColor" stroke="none" />
        <circle cx="18" cy="18" r="1.25" fill="currentColor" stroke="none" />
      </svg>
    </span>
  );
}
