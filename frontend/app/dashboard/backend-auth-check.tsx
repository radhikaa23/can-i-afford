"use client";

import { useEffect, useState } from "react";

import { ApiError, apiRequest } from "@/lib/api";

type ProtectedResponse = {
  authenticated: boolean;
  user: { id: string; email: string | null };
};

type CheckState =
  | { status: "checking" }
  | { status: "verified" }
  | { status: "failed"; message: string };

export function BackendAuthCheck() {
  const [state, setState] = useState<CheckState>({ status: "checking" });

  useEffect(() => {
    let active = true;

    apiRequest<ProtectedResponse>("/protected")
      .then((result) => {
        if (active) {
          setState(
            result.authenticated
              ? { status: "verified" }
              : { status: "failed", message: "The backend did not confirm this session." },
          );
        }
      })
      .catch((error: unknown) => {
        if (!active) return;
        const message =
          error instanceof ApiError && error.status === 401
            ? "The backend rejected this session. Please log in again."
            : "Could not reach the backend. Check that the API is running.";
        setState({ status: "failed", message });
      });

    return () => {
      active = false;
    };
  }, []);

  if (state.status === "checking") {
    return <p className="mt-5 text-sm text-zinc-500">Checking secure API session…</p>;
  }

  if (state.status === "failed") {
    return <p className="mt-5 text-sm text-amber-800" role="status">{state.message}</p>;
  }

  return (
    <p className="mt-5 flex items-center gap-2 text-sm font-medium text-emerald-800" role="status">
      <span aria-hidden="true" className="h-2 w-2 rounded-full bg-emerald-600" />
      Backend verified your session.
    </p>
  );
}
