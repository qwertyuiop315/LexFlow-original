import type { Metadata } from "next";
import "@fontsource/tinos/latin-400.css";
import "@fontsource/tinos/latin-700.css";
import "@fontsource/noto-serif-sc/900.css";
import "@fontsource-variable/geist/index.css";
import "@fontsource-variable/noto-sans-sc/index.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/ui.css";
import "./styles/shell.css";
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
