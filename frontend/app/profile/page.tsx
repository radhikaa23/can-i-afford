import { Suspense } from "react";

import { WorkspaceShell } from "@/components/workspace-shell";
import { WorkspaceLoading } from "@/components/workspace-loading";
import { requireUser } from "@/lib/supabase/session";
import { ProfileView } from "./profile-view";

export default function ProfilePage() {
  return <Suspense fallback={<WorkspaceLoading />}><ProfileContent /></Suspense>;
}

async function ProfileContent() {
  const user = await requireUser();
  return <WorkspaceShell email={user.email ?? ""} active="/profile" eyebrow="Profile"><ProfileView email={user.email ?? ""} /></WorkspaceShell>;
}
