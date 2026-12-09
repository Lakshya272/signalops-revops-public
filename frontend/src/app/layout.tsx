import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "SignalOps — RevOps Account Intelligence & CRM Sync Engine",
  description:
    "Automated enterprise account intelligence, citation-grounded commercial briefs, deterministic ICP scoring, and live HubSpot + Slack synchronization for Techolution RevOps.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning className="h-full antialiased">
      <body
        suppressHydrationWarning
        className="min-h-full bg-[#FAFAF8] text-[#141413] flex flex-col"
      >
        {children}
      </body>
    </html>
  );
}
