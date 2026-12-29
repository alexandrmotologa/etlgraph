import { Suspense } from "react";
import { QuarantineClient } from "@/components/QuarantineClient";

export default function QuarantinePage() {
  return (
    <Suspense
      fallback={
        <div className="space-y-4">
          <div className="h-9 w-72 animate-pulse rounded bg-[#E2E8F0]" />
          <div className="h-48 animate-pulse rounded-lg bg-[#E2E8F0]" />
        </div>
      }
    >
      <QuarantineClient />
    </Suspense>
  );
}
