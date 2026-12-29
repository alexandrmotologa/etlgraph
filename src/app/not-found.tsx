import Link from "next/link";
import { ArrowLeft } from "lucide-react";

export default function NotFound() {
  return (
    <div className="grid-surface mx-auto mt-12 max-w-md rounded-lg p-8 text-center">
      <h1 className="text-lg font-semibold text-[#0F172A]">Page not found</h1>
      <p className="mt-2 text-sm text-[#475569]">
        Return to the pipeline studio to upload or review tabular datasets.
      </p>
      <Link
        href="/"
        className="mt-6 inline-flex min-h-[40px] items-center gap-2 whitespace-nowrap rounded-md bg-[#0F766E] px-4 py-2 text-sm font-medium text-white transition-transform duration-100 hover:bg-[#115E59] active:scale-[0.98]"
      >
        <ArrowLeft className="h-4 w-4 shrink-0" aria-hidden="true" />
        Back to studio
      </Link>
    </div>
  );
}
