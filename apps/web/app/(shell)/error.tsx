"use client";

import { useEffect } from "react";
import { ErrorState } from "@/components/error-state";

export default function ShellError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return <ErrorState title="Something broke" body={error.message || "An unexpected error occurred while rendering this page."} retry={reset} />;
}
