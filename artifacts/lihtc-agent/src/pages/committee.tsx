import { ExceptionNotice } from "@/components/deal/verdict";
import { getListCommitteeQueryKey, useListCommittee } from "@workspace/api-client-react";
import { Link } from "wouter";
import { PageHead } from "@/components/shell";
import { ErrorState, Section, Sk } from "@/components/ui-kit";
import { STAGE_LABEL } from "@/lib/fmt";

export default function Committee() {
  const q = useListCommittee({query:{queryKey:getListCommitteeQueryKey(),refetchOnMount:"always"}});
  if (q.isLoading) return <Sk className="h-64" />;
  if (q.isError) return <ErrorState onRetry={() => q.refetch()} />;
  return (
    <>
      <PageHead kicker="Investment committee" title="Committee register" />
      <Section title="Submitted deals" kicker={`${q.data?.length ?? 0}`}>
        {q.data?.map((i) => (
          <Link key={i.dealId} href={`/deals/${i.dealId}?tab=Committee`} className="flex flex-wrap justify-between gap-3 px-4 py-3 border-b border-border hover:bg-muted">
            <b>{i.name}</b><ExceptionNotice value={i.exception} />
            <span className="font-mono text-xs uppercase">{i.status} · {STAGE_LABEL[i.stage]}</span>
          </Link>
        ))}
        {!q.data?.length && <p className="p-4 text-sm">Nothing has been submitted. Open a deal and use its Committee tab.</p>}
      </Section>
    </>
  );
}
