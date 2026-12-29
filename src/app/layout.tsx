import type { Metadata } from "next";
import { Inter, JetBrains_Mono, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";
import { NavBar } from "@/components/NavBar";

const inter = Inter({
  subsets: ["latin", "cyrillic"],
  variable: "--font-inter",
  display: "swap",
});

const plusJakarta = Plus_Jakarta_Sans({
  subsets: ["latin"],
  variable: "--font-jakarta",
  weight: ["500", "600", "700"],
  display: "swap",
});

const jetbrainsMono = JetBrains_Mono({
  subsets: ["latin", "cyrillic"],
  variable: "--font-jetbrains",
  weight: ["400", "500", "600"],
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL("https://etlgraph.vercel.app"),
  title: "etlgraph | Tabular Data Cleaning & Schema-Mapping Studio",
  description:
    "Interactive LangGraph tabular data-cleaning, multilingual schema mapping, ISO 7064 Mod-97 IBAN validation, human-in-the-loop diff review, and PostgreSQL/RAG export.",
  openGraph: {
    title: "etlgraph | Tabular Data Cleaning & Schema-Mapping Studio",
    description:
      "Interactive LangGraph tabular data-cleaning, multilingual schema mapping, ISO 7064 Mod-97 IBAN validation, and PostgreSQL/RAG export.",
    type: "website",
    url: "https://etlgraph.vercel.app",
    siteName: "etlgraph",
  },
  twitter: {
    card: "summary",
    title: "etlgraph | Tabular Data Cleaning & Schema-Mapping Studio",
    description:
      "Multilingual schema mapping, integer-cent normalization, Mod-97 IBAN validation, and human-gated Postgres/RAG export.",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${plusJakarta.variable} ${jetbrainsMono.variable}`}
    >
      <body className="flex min-h-[100dvh] flex-col bg-[#F8FAFC] text-[#0F172A]">
        <NavBar />
        <main className="mx-auto w-full min-w-0 max-w-[1440px] flex-1 px-4 py-6 sm:px-6 lg:px-8">
          {children}
        </main>
        <footer className="border-t border-[#E2E8F0] bg-[#FFFFFF]">
          <div className="mx-auto flex w-full max-w-[1440px] flex-wrap items-center justify-between gap-3 px-4 py-4 text-xs text-[#475569] sm:px-6 lg:px-8">
            <span className="font-medium text-[#0F172A]">etlgraph</span>
            <span className="font-mono-data">
              Deterministic normalization · Integer cents · ISO 7064 Mod-97 · Formula-safe CSV
            </span>
          </div>
        </footer>
      </body>
    </html>
  );
}
