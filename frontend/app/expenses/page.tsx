import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { ExpensesView } from "./expenses-view";

export default function ExpensesPage() {
  return <Suspense fallback={<WorkspaceLoading />}><ExpensesContent /></Suspense>;
}

async function ExpensesContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/expenses" eyebrow="Expenses"><ExpensesView /></WorkspaceShell>;
}
