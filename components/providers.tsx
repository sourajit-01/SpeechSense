"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({ defaultOptions: {
    queries: { retry: false, staleTime: 10_000, refetchOnWindowFocus: false },
  }}));
  useEffect(() => {
    document.documentElement.dataset.theme = localStorage.getItem("speechsense-theme") || "dark";
  }, []);
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
