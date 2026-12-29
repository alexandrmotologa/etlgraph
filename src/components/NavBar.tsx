"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Database, GitMerge, Menu, ShieldAlert, X } from "lucide-react";
import { useState } from "react";

const NAV_ITEMS = [
  { href: "/", label: "Pipeline Studio", icon: GitMerge },
  { href: "/quarantine", label: "Quarantine", icon: ShieldAlert },
  { href: "/records", label: "Clean Ledger", icon: Database },
];

export function NavBar() {
  const pathname = usePathname();
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-[#FFFFFF]">
      <div className="mx-auto flex h-16 w-full max-w-[1440px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        <div className="flex min-w-0 items-center gap-6">
          <Link
            href="/"
            className="flex shrink-0 items-center gap-2.5 whitespace-nowrap text-[#0F172A] focus-visible:rounded-md"
          >
            <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md border border-[#99F6E4] bg-[#F0FDFA] text-[#0F766E]">
              <GitMerge className="h-4 w-4" aria-hidden="true" />
            </span>
            <span className="text-base font-semibold tracking-[-0.02em]">etlgraph</span>
          </Link>

          <nav aria-label="Primary" className="hidden items-center gap-1 md:flex">
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
              const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  className={`inline-flex shrink-0 items-center gap-2 whitespace-nowrap rounded-md px-3 py-2 text-sm font-medium transition-colors duration-150 ${
                    active
                      ? "bg-[#F0FDFA] text-[#0F766E] ring-1 ring-inset ring-[#99F6E4]"
                      : "text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{label}</span>
                </Link>
              );
            })}
          </nav>
        </div>

        <div className="hidden shrink-0 items-center gap-2 md:flex">
          <span className="font-mono-data inline-flex shrink-0 items-center whitespace-nowrap rounded-full border border-[#E2E8F0] bg-[#F8FAFC] px-2.5 py-1 text-xs font-medium text-[#475569]">
            HITL Gate · 85%
          </span>
        </div>

        <button
          type="button"
          onClick={() => setMobileOpen((prev) => !prev)}
          aria-expanded={mobileOpen}
          aria-label={mobileOpen ? "Close navigation menu" : "Open navigation menu"}
          className="inline-flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-md border border-[#E2E8F0] text-[#0F172A] transition-colors hover:bg-[#F1F5F9] md:hidden"
        >
          {mobileOpen ? (
            <X className="h-5 w-5" aria-hidden="true" />
          ) : (
            <Menu className="h-5 w-5" aria-hidden="true" />
          )}
        </button>
      </div>

      {mobileOpen && (
        <nav
          aria-label="Mobile"
          className="border-t border-[#E2E8F0] bg-[#FFFFFF] px-4 py-3 md:hidden"
        >
          <div className="flex flex-col gap-1">
            {NAV_ITEMS.map(({ href, label, icon: Icon }) => {
              const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  onClick={() => setMobileOpen(false)}
                  className={`flex min-h-[44px] items-center gap-2.5 whitespace-nowrap rounded-md px-3 py-2 text-sm font-medium ${
                    active
                      ? "bg-[#F0FDFA] text-[#0F766E] ring-1 ring-inset ring-[#99F6E4]"
                      : "text-[#475569] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  <span>{label}</span>
                </Link>
              );
            })}
          </div>
        </nav>
      )}
    </header>
  );
}
