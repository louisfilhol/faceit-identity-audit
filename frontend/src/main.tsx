// SPDX-License-Identifier: AGPL-3.0-only
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "@fontsource-variable/archivo/wght.css";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/compare.css";
import "./styles/cases.css";

// Errors from queries are surfaced inline in the views; an unhandled
// rejection log for every failed poll would be noise, so keep the console
// clean while components own error rendering.
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>
  </StrictMode>,
);
