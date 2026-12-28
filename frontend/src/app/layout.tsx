import type { Metadata } from "next";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { cn } from "@/lib/utils";
import { TooltipProvider } from "@/components/ui/tooltip";
import { Toaster } from "@/components/ui/sonner";
import { AuthProvider } from "@/components/providers/auth-context";
import { WorkspaceUiProvider } from "@/components/providers/workspace-ui-context";

const inter = Inter({
  variable: "--font-inter",
  subsets: ["latin"],
});

const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Operiq AI — Enterprise Knowledge & Operations Copilot",
  description:
    "Permission-aware internal enterprise AI assistant for organizational knowledge and support operations.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={cn("h-full antialiased", inter.variable, jetbrainsMono.variable)}
    >
      <body className="min-h-full bg-background font-sans text-foreground antialiased">
        <TooltipProvider delay={200}>
          <AuthProvider>
            <WorkspaceUiProvider>
              {children}
              <Toaster position="bottom-right" richColors closeButton />
            </WorkspaceUiProvider>
          </AuthProvider>
        </TooltipProvider>
      </body>
    </html>
  );
}
