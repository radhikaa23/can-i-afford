import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { BudgetsView } from "./budgets-view";

export default function BudgetsPage() {
  return <Suspense fallback={<WorkspaceLoading />}><BudgetsContent /></Suspense>;
}

async function BudgetsContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/budgets" eyebrow="Budgets"><BudgetsView /></WorkspaceShell>;
}
