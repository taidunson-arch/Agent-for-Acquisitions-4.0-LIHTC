import { useQueryClient } from "@tanstack/react-query";
import { getListDealsQueryKey, useCreateDeal, useExtractIntake, type IntakeDraft } from "@workspace/api-client-react";
import { useState } from "react";
import { useLocation } from "wouter";
import { PageHead } from "@/components/shell";
import { Btn, Section } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { readSource } from "@/intake/files";
import { errorText, num, usd } from "@/lib/fmt";

type Doc = { fileName: string; text: string };

export default function Intake() {
  const extract = useExtractIntake();
  const create = useCreateDeal();
  const client = useQueryClient();
  const { toast } = useToast();
  const [, go] = useLocation();
  const [docs, setDocs] = useState<Doc[]>([]);
  const [draft, setDraft] = useState<IntakeDraft | null>(null);
  const [name, setName] = useState("");
  const [reading, setReading] = useState(false);
  const fail = (title: string, description: string) => toast({ title, description, variant: "destructive" });

  async function add(files: FileList | null) {
    setReading(true);
    const next = [...docs];
    for (const file of Array.from(files ?? [])) {
      try {
        for (const s of await readSource(file)) next.push({ fileName: s.fileName, text: s.text.slice(0, 400000) });
      } catch (e) {
        fail(file.name, (e as Error).message);
      }
    }
    if (next.length > 8) fail("Too many documents", "Only the first eight are kept.");
    setDocs(next.slice(0, 8));
    setDraft(null);
    setReading(false);
  }

  const spec = (draft?.spec ?? {}) as Record<string, any>;
  const mix: any[] = spec.unit_mix ?? [];
  const budget: any[] = spec.budget ?? [];
  return (
    <>
      <PageHead kicker="Intake" title="Deal package" />
      <Section title="Documents" kicker="Rent roll, budget, term sheets, award letters" className="mb-6">
        <div className="p-4 space-y-3">
          <input type="file" multiple accept=".pdf,.xlsx,.csv,.tsv,.txt" aria-label="Deal documents" disabled={reading} onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
          <p className="text-xs text-muted-foreground">PDF, Excel, CSV or text. Document text is sent to an AI model to extract figures; your original files are not stored.</p>
          {docs.map((d, i) => (
            <div key={i} className="flex justify-between border border-border px-3 py-2 text-sm">
              <span className="truncate">{d.fileName}</span>
              <button className="underline" onClick={() => { setDocs(docs.filter((_, j) => j !== i)); setDraft(null); }}>Remove</button>
            </div>
          ))}
          <Btn disabled={!docs.length || extract.isPending || reading}
            onClick={() => extract.mutate({ data: { documents: docs } }, {
              onSuccess: (r) => { setDraft(r); setName((r.spec as any).deal?.deal_name ?? ""); },
              onError: (e) => fail("Extraction failed", errorText(e)),
            })}>
            {reading ? "Reading files…" : extract.isPending ? "Extracting… (up to a minute)" : "Extract deal inputs"}
          </Btn>
        </div>
      </Section>
      {draft && (
        <Section title="Review before creating" kicker="Only figures stated in your documents">
          <div className="p-4 space-y-4 text-sm">
            <label className="block max-w-sm"><span className="eyebrow block mb-1">Deal name</span>
              <input className="field" maxLength={160} value={name} onChange={(e) => setName(e.target.value)} />
            </label>
            <div className="grid sm:grid-cols-3 gap-3 font-mono text-xs">
              <div>Units: {num(spec.deal?.total_units || null)}</div>
              <div>Unit types: {mix.length}</div>
              <div>Budget: {budget.length} lines, {usd(budget.reduce((s, b) => s + (Number(b.amount) || 0), 0))}</div>
            </div>
            {!!draft.missing.length && <div className="border border-gold bg-gold/10 p-3"><b>Still needed before underwriting:</b> {draft.missing.join(", ")}. You can add these on the deal's Inputs tab.</div>}
            {!!draft.warnings.length && <ul className="list-disc pl-5">{draft.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>}
            <details><summary className="cursor-pointer underline">All extracted inputs</summary>
              <pre className="mt-2 text-xs overflow-auto max-h-96 bg-muted p-3">{JSON.stringify(spec, null, 2)}</pre>
            </details>
            <Btn disabled={create.isPending} onClick={() => create.mutate({ data: { name: name.trim() || undefined, spec: draft.spec } }, {
              onSuccess: (d) => { client.invalidateQueries({ queryKey: getListDealsQueryKey() }); go(`/deals/${d.id}`); },
              onError: (e) => fail("Could not create the deal", errorText(e)),
            })}>{create.isPending ? "Creating…" : "Create deal"}</Btn>
          </div>
        </Section>
      )}
    </>
  );
}
