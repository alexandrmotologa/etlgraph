"use client";

import { AlertTriangle, RotateCcw } from "lucide-react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="grid-surface mx-auto mt-12 max-w-lg rounded-lg p-8 text-center">
      <div className="mx-auto mb-4 flex h-11 w-11 items-center justify-center rounded-full border border-[#FECDD3] bg-[#FFF1F2] text-[#BE123C]">
        <AlertTriangle className="h-5 w-5" aria-hidden="true" />
      </div>
      <h1 className="text-lg font-semibold text-[#0F172A]">Something went wrong</h1>
      <p className="mt-2 text-sm text-[#475569]">
        {error.message || "The interface hit an unexpected error while rendering this view."}
      </p>
      <button
        type="button"
        onClick={reset}
        className="mt-6 inline-flex min-h-[40px] cursor-pointer items-center gap-2 whitespace-nowrap rounded-md bg-[#0F766E] px-4 py-2 text-sm font-medium text-white transition-transform duration-100 hover:bg-[#115E59] active:scale-[0.98]"
      >
        <RotateCcw className="h-4 w-4 shrink-0" aria-hidden="true" />
        Try again
      </button>
    </div>
  );
}
