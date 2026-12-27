import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Presentation, LoaderCircle } from "lucide-react";
import { appBase, inDemo, modeHref } from "@/lib/portfolio-mode";
import { useAccess } from "@/lib/identity";

export function ModeSwitch() {
  return inDemo ? (
    <div className="flex items-center justify-between flex-wrap gap-2 px-4 py-3 md:px-8 bg-gold/20 border-b border-gold/50 text-ink text-sm print:hidden">
      <div className="flex items-center flex-wrap gap-x-3 gap-y-1">
        <strong className="flex items-center gap-2">
          <Presentation size={17} />
          Demo Mode
        </strong>
        <span>Shared practice portfolio · Live deals are separate</span>
      </div>
      <a
        className="inline-flex items-center gap-1.5 underline underline-offset-4 font-medium"
        data-mode-switch="true"
        href={modeHref}
      >
        <ArrowLeft size={15} />
        Exit Demo Mode
      </a>
    </div>
  ) : (
    <a
      data-mode-switch="true"
      href={modeHref}
      className="inline-flex items-center gap-2 text-sm border border-ink/30 hover:bg-muted px-3 py-2 font-medium print:hidden"
    >
      <Presentation size={16} />
      Demo Mode
    </a>
  );
}

export async function prepareDemo(signal: AbortSignal) {
  const response = await fetch(`${appBase}/api/demo/start`, { method: "POST", signal });
  const data = await response.json().catch(() => null);
  if (!response.ok || data?.ready !== true)
    throw new Error(data?.error ?? "Could not prepare the practice portfolio. Please retry.");
  return true;
}
export function DemoReady({ children }: { children: ReactNode }) {
  const { firm, email } = useAccess();
  const q = useQuery({
    queryKey: ["practice-ready", firm, email],
    queryFn: ({ signal }) => prepareDemo(signal),
    staleTime: Infinity,
    retry: false,
  });
  if (q.data) return children;
  return (
    <div className="panel p-6 max-w-xl mx-auto my-10" role={q.isError ? "alert" : "status"}>
      <div className="eyebrow mb-2">Demo Mode</div>
      {q.isError ? (
        <>
          <p>{q.error.message}</p>
          <button className="underline mt-4" onClick={() => q.refetch()}>
            Retry setup
          </button>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl flex items-center gap-3">
            <LoaderCircle className="animate-spin" size={20} />
            Opening practice portfolio
          </h1>
          <p className="mt-2 text-sm">
            The first visit builds and verifies four Excel models. Later visits reopen your team’s saved demo deals.
          </p>
        </>
      )}
    </div>
  );
}
