import type { Metadata, Viewport } from "next";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700.css";
import "@fontsource/barlow-condensed/800.css";
import "./globals.css";
import { Shell } from "@/components/Shell";

export const metadata: Metadata = {
  title: { default: "Parcelmend: a support agent that asks before it pays", template: "%s | Parcelmend" },
  description:
    "Demo of a support agent that investigates tickets, issues refunds within limits set in code, and asks a person when it should. Simulated store.",
};
export const viewport: Viewport = { themeColor: "#cad7f0" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
