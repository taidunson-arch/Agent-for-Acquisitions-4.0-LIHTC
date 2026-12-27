import { useQueryClient } from "@tanstack/react-query";
import { getListBuyBoxesQueryKey, getListDealsQueryKey, getListCommitteeQueryKey, useCreateBuyBox, useDeleteBuyBox, useListBuyBoxes } from "@workspace/api-client-react";
import { useState } from "react";
import { PageHead } from "@/components/shell";
import { Btn, ErrorState, Section, Sk } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { errorText, usd } from "@/lib/fmt";

const FIELDS = [
  ["minDcr", "Minimum DCR (15 yrs)", "1.10"],
  ["maxDeferredFeePct", "Max deferred fee, % of fee", "50"],
  ["maxTdcPerUnit", "Max TDC per unit, $", "400000"],
  ["minLpIrrPct", "Minimum LP IRR, %", "5.5"],
] as const;

export default function BuyBoxes() {
  const q = useListBuyBoxes();
  const create = useCreateBuyBox();
  const remove = useDeleteBuyBox();
  const client = useQueryClient();
  const { toast } = useToast();
  const initial = Object.fromEntries([["name", ""], ...FIELDS.map((f) => [f[0], f[2]])]);
  const [form, setForm] = useState<Record<string, string>>(initial);
  const refresh = () => {
    client.invalidateQueries({ queryKey: getListBuyBoxesQueryKey() });
    client.invalidateQueries({ queryKey: getListDealsQueryKey() });
    client.invalidateQueries({ queryKey: getListCommitteeQueryKey() });
    client.invalidateQueries({ predicate: q => String(q.queryKey[0]).startsWith("/api/deals/") });
  };
  const failed = (e: unknown) => toast({ title: errorText(e), variant: "destructive" });
  const valid = form.name.trim() && FIELDS.every(([k]) => form[k].trim() !== "" && Number.isFinite(Number(form[k])));
  return (
    <>
      <PageHead kicker="Acquisition criteria" title="Buy boxes" />
      <p className="text-sm mb-4 max-w-2xl">A buy box screens a deal against your own criteria. It sits beside the model verdict and never changes it.</p>
      <Section title="New buy box" className="mb-6">
        <form className="p-4 grid sm:grid-cols-3 lg:grid-cols-5 gap-3 items-end" onSubmit={(e) => {
          e.preventDefault();
          create.mutate({ data: { name: form.name.trim(), minDcr: +form.minDcr, maxDeferredFeePct: +form.maxDeferredFeePct, maxTdcPerUnit: +form.maxTdcPerUnit, minLpIrrPct: +form.minLpIrrPct } },
            { onSuccess: () => { setForm(initial); refresh(); }, onError: failed });
        }}>
          {[["name", "Name"], ...FIELDS].map(([k, label]) => (
            <label key={k}><span className="eyebrow block mb-1">{label}</span>
              <input className="field" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
            </label>
          ))}
          <Btn type="submit" disabled={!valid || create.isPending}>Add buy box</Btn>
        </form>
      </Section>
      {q.isLoading ? <Sk className="h-32" /> : q.isError ? <ErrorState onRetry={() => q.refetch()} /> : (
        <Section title="Saved">
          <div className="overflow-auto">
            <table className="dt w-full">
              <thead><tr><th>Name</th><th>Min DCR</th><th>Max deferred</th><th>Max TDC / unit</th><th>Min LP IRR</th><th /></tr></thead>
              <tbody>
                {q.data?.map((b) => (
                  <tr key={b.id}>
                    <td>{b.name}</td><td>{b.minDcr.toFixed(2)}x</td><td>{b.maxDeferredFeePct}%</td><td>{usd(b.maxTdcPerUnit)}</td><td>{b.minLpIrrPct}%</td>
                    <td><Btn variant="ghost" onClick={() => confirm(`Delete ${b.name}?`) && remove.mutate({ id: b.id }, { onSuccess: refresh, onError: failed })}>Delete</Btn></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!q.data?.length && <p className="p-4 text-sm">No buy boxes yet.</p>}
        </Section>
      )}
    </>
  );
}
