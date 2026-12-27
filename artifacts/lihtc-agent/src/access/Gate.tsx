import { useClerk, useUser } from "@clerk/react";
import { getGetAccessQueryKey, useGetAccess } from "@workspace/api-client-react";
import type { ReactNode } from "react";
import { Btn, Sk } from "@/components/ui-kit";
import { Identity } from "@/lib/identity";

export function Gate({ children }: { children: ReactNode }) {
  const { user } = useUser();
  const { signOut } = useClerk();
  const q = useGetAccess({ query: { queryKey: [...getGetAccessQueryKey(), user?.id], refetchOnWindowFocus: true, retry: false } });
  if (q.data && !q.isError) return <Identity.Provider value={q.data}>{children}</Identity.Provider>;
  if (q.isLoading) return <Sk className="h-screen" />;
  const denied = (q.error as { status?: number } | null)?.status === 403;
  return (
    <div className="min-h-[100dvh] flex items-center justify-center p-6">
      <div className="panel p-8 max-w-md text-center space-y-4">
        <h1 className="font-display text-2xl">{denied ? "Access not authorized" : "Could not check access"}</h1>
        <p className="text-sm text-muted-foreground">
          {denied ? `Ask your firm administrator to add ${user?.primaryEmailAddress?.emailAddress ?? "your verified email"} to the team.` : (q.error as {data?:{error?:string}})?.data?.error ?? "The service did not respond."}
        </p>
        <div className="flex justify-center gap-3">
          <Btn onClick={() => q.refetch()}>Check again</Btn>
          <Btn variant="line" onClick={() => signOut({ redirectUrl: import.meta.env.BASE_URL })}>Sign out</Btn>
        </div>
      </div>
    </div>
  );
}
