import Image from "next/image";
import { cn } from "@/lib/utils";

interface BrandMarkProps {
  className?: string;
  size?: "sm" | "md" | "lg";
}

const SIZE_CLASSES = {
  sm: "size-7",
  md: "size-8",
  lg: "size-10",
};

export function BrandMark({ className, size = "md" }: BrandMarkProps) {
  return (
    <Image
      src="/operiq-logo.png"
      alt=""
      width={40}
      height={40}
      loading="eager"
      unoptimized
      className={cn("shrink-0 object-contain", SIZE_CLASSES[size], className)}
    />
  );
}
