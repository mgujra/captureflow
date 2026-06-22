import "./globals.css";
import type { Metadata } from "next";
import Link from "next/link";
import { getSnapshot } from "@/lib/data";

export const metadata: Metadata = {
  title: "CaptureFlow — Opportunity Manager",
  description: "Federal opportunity-to-proposal multi-agent system",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  const todoCount = getSnapshot().todos.length;
  return (
    <html lang="en">
      <head>
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Public+Sans:wght@400;600;700&display=swap"
        />
      </head>
      <body>
        <div className="gov-banner">
          <div className="inner">
            <span>★</span>
            <span>An official-style demonstration system. Data is synthetic; opportunities are public (SAM.gov).</span>
          </div>
        </div>
        <header className="site-header">
          <div className="inner">
            <Link href="/" className="brand">
              <span className="dot" />
              <span className="brand-text">
                <span className="brand-name">CaptureFlow</span>
                <span className="brand-tag">AI agents tackling federal opportunities and drafting proposals</span>
              </span>
            </Link>
            <nav className="nav">
              <Link href="/">Dashboard</Link>
              <Link href="/todos">
                To-dos{todoCount ? <span className="pill">{todoCount}</span> : null}
              </Link>
              <Link href="/help" data-tour="help">How it works</Link>
            </nav>
          </div>
        </header>
        <main className="container">{children}</main>
      </body>
    </html>
  );
}
