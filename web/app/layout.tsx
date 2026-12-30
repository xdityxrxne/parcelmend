import type { Metadata, Viewport } from "next";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow/700.css";
import "./globals.css";
import { Shell } from "@/components/Shell";

export const metadata: Metadata = {
  title: { default: "Parcelmend: a shop assistant that solves order problems", template: "%s | Parcelmend" },
  description:
    "Demo of an AI support assistant for online shops. It looks up orders, gives refunds within limits, and asks a person when it should. Simulated shop.",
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
