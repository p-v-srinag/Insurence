import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "The Policy Truthteller — Insurance Claim Auditor",
  description:
    "Zero-hallucination RAG audit of Indian health & motor insurance policies. Find the hidden denial traps, compute your true payout, and draft the Ombudsman appeal that wins.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="bg-canvas text-slate-800">{children}</body>
    </html>
  );
}
