import type { Metadata, Viewport } from "next";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow/700.css";
import "./globals.css";
import { Shell } from "@/components/Shell";
import { AUTHOR, SITE } from "@/lib/site";

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: { default: "Parcelmend: agentic AI customer support chatbot, live demo", template: "%s | Parcelmend" },
  description:
    "Try an agentic AI chatbot for online shops. It looks up orders, gives refunds within limits set in code, and asks a person before big ones. Built by Aditya Rane with LangGraph, FastAPI and Next.js. Simulated shop.",
  authors: [{ name: "Aditya Rane", url: AUTHOR }],
  openGraph: { type: "website", siteName: "Parcelmend" },
  twitter: { card: "summary_large_image" },
};
export const viewport: Viewport = { themeColor: "#14181f" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
