import type { Metadata } from "next";
import "./globals.css";
import "./workspace-refinements.css";
import "./progress.css";
import "./workbench-ui.css";
import "./interface-system.css";
import "./demo-workflow.css";
import "./legal-business.css";
import "./content-matters.css";
import "./workspace-modes.css";
import "./desk.css";
import { AppShell } from "@/components/AppShell";
import { AccessGate } from "@/components/AccessGate";
import { ConfirmationProvider } from "@/components/ConfirmationProvider";
import { APPEARANCE_SCRIPT } from "@/lib/appearance-bootstrap";

export const metadata: Metadata = {
  title: "LexFlow · 法律工作系统",
  description: "案件管理、内容核验与法律文书"
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="zh-CN" data-scroll-behavior="smooth" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: APPEARANCE_SCRIPT }} /></head>
      <body>
        <ConfirmationProvider>
          <AccessGate><AppShell>{children}</AppShell></AccessGate>
        </ConfirmationProvider>
      </body>
    </html>
  );
}
