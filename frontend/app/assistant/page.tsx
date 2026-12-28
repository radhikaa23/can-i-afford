import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { AssistantWorkspace } from "./assistant-workspace";

export default function AssistantPage() {
  return <Suspense fallback={<WorkspaceLoading />}><AssistantContent /></Suspense>;
}

async function AssistantContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/assistant" eyebrow="AI assistant"><AssistantWorkspace email={user.email ?? ""} /></WorkspaceShell>;
}

