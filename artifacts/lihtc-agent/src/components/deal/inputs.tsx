import { useEffect, useState } from "react";
import { Btn, Section } from "@/components/ui-kit";
import type { Any } from "@/lib/deal";
import { OPTION_LABEL, TYPE_LABEL } from "@/lib/fmt";

type Kind = "date" | "text" | "money" | "int" | "pct" | "bool" | string[];
type Field = [path: string, label: string, kind: Kind];

const GROUPS: [string, Field[]][] = [
  ["Deal", [
    ["deal.deal_name", "Name", "text"], ["deal.sponsor", "Sponsor", "text"], ["deal.address", "Address", "text"], ["deal.deal_state", "State", "text"],
    ["deal.deal_type", "Deal type", Object.keys(TYPE_LABEL)], ["deal.total_units", "Total units", "int"],
    ["deal.setaside_election", "Set-aside", ["40_60", "20_50", "average_income"]], ["deal.obbba_status", "OBBBA status", ["post_obbba", "pre_obbba", "n_a"]],
    ["deal.qct_dda", "In a QCT / DDA", "bool"], ["deal.pis_year", "Placed-in-service year", "int"],
  ]],
  ["Analyst exception · requires reviewer and approver acceptance", [
    ["verdict_override", "Analyst override", ["","Go","Conditional","No-Go"]],
    ["verdict_override_reason", "Reason (4 distinct words, 20 letters or digits)", "text"],
  ]],
  ["Assumption dates", [
    ["assumption_vintage.date", "Assumptions date", "date"],
    ["assumption_vintage.ami_effective_date", "Rent limits effective date", "date"],
    ["assumption_vintage.ua_effective_date", "Utility allowance effective date", "date"],
    ["assumption_vintage.qap_year", "QAP year", "int"],
  ]],
  ["Credit and bonds", [
    ["credit.credit_pricing", "Credit pricing, $ per credit", "money"], ["credit.applicable_pct", "Applicable %", "pct"],
    ["credit.credit_requested", "Credit requested", "money"], ["credit.tbl", "Threshold basis limit", "money"], ["bond.proceeds", "Bond proceeds (4% deals)", "money"],
  ]],
  ["Debt and construction", [
    ["debt.perm.rate", "Permanent rate, %", "pct"], ["debt.perm.term_years", "Term, years", "int"], ["debt.perm.amort_years", "Amortization, years", "int"],
    ["debt.perm.dcr_required", "Required DCR", "money"], ["debt.perm.sizing_mode", "Loan sizing", ["constrained", "upstream"]], ["debt.perm.loan_amount", "Loan amount (upstream only)", "money"],
    ["debt.grants", "Grants", "money"], ["debt.gp_equity", "GP equity", "money"],
    ["construction.rate", "Construction rate, %", "pct"], ["construction.construction_months", "Construction months", "int"], ["construction.term_months", "Loan term, months", "int"],
  ]],
  ["Counterparties", [
    ["parties.syndicator", "Syndicator", "text"], ["parties.construction_lender", "Construction lender", "text"], ["parties.perm_lender", "Permanent lender", "text"],
  ]],
  ["Operations (Year 1)", [
    ["operations.vacancy_pct", "Vacancy, %", "pct"], ["operations.other_income_y1", "Other income", "money"],
    ["operations.replacement_reserve_per_unit", "Reserve per unit", "money"],
    ...["taxes", "insurance", "utilities", "repairs_maintenance", "payroll", "admin", "marketing", "other"].map((k): Field => [`operations.opex.${k}`, k.replaceAll("_", " "), "money"]),
  ]],
];

type Column = [key: string, label: string, kind: Kind];
const TABLES: [string, string, Column[], Any][] = [
  ["unit_mix", "Unit mix", [["type", "Type", "text"], ["units", "Units", "int"], ["sf", "Sq ft", "int"], ["ami_pct", "AMI %", "pct"], ["rent_basis", "Rent basis", ["lihtc", "pbv_hap", "market"]], ["gross_rent", "Gross rent", "money"], ["utility_allowance", "Utility allow.", "money"], ["lihtc", "LIHTC (1/0)", "int"], ["max_lihtc_rent", "Max rent", "money"]], { rent_basis: "lihtc", lihtc: 1, ami_pct: 0.6 }],
  ["budget", "Development budget", [["name", "Line", "text"], ["amount", "Amount", "money"], ["category", "Category", ["land", "acq_building", "hard", "contingency", "soft", "financing", "reserves", "developer_fee", "other"]], ["eligible", "Eligible (1/0)", "int"]], { category: "hard", eligible: 1 }],
  ["debt.soft_sources", "Soft sources (up to 4)", [["name", "Source", "text"], ["amount", "Amount", "money"], ["mandatory", "Must-pay", "bool"], ["rate", "Rate %", "pct"], ["term_years", "Term", "int"], ["annual_payment", "Annual payment", "money"]], { mandatory: false }],
];

const get = (o: Any, path: string) => path.split(".").reduce<any>((v, k) => v?.[k], o);
function set(o: Any, path: string, value: unknown): Any {
  const [k, ...rest] = path.split(".");
  const next = { ...o };
  if (rest.length) next[k] = set(o[k] ?? {}, rest.join("."), value);
  else if (value === undefined) delete next[k];
  else next[k] = value;
  return next;
}

function Input({ kind, value, onChange, label }: { kind: Kind; value: unknown; onChange: (v: unknown) => void; label: string }) {
  const shown = value == null ? "" : typeof value === "string" ? value : kind === "pct" ? String(+(Number(value) * 100).toFixed(6)) : String(value);
  const [text, setText] = useState<string | null>(null);
  if (kind === "bool") return <input type="checkbox" aria-label={label} checked={!!value} onChange={(e) => onChange(e.target.checked)} />;
  if (Array.isArray(kind))
    return (
      <select className="field" aria-label={label} value={shown} onChange={(e) => onChange(e.target.value)}>
        {!kind.includes(shown) && <option value={shown}>{shown || "—"}</option>}
        {kind.map((o) => <option key={o} value={o}>{o ? OPTION_LABEL[o] ?? o.replaceAll("_", " ") : "None"}</option>)}
      </select>
    );
  if (kind === "date") return <input className="field" type="date" min="1900-01-01" aria-label={label} value={shown} onChange={(e) => onChange(e.target.value || undefined)} />;
  if (kind === "text") return <input className="field min-w-24" aria-label={label} value={shown} onChange={(e) => onChange(e.target.value)} />;
  return (
    <input aria-invalid={typeof value === "string"} className="field num min-w-20 aria-invalid:border-signal" inputMode="decimal" aria-label={label} value={text ?? shown} onBlur={() => setText(null)}
      onChange={(e) => {
        setText(e.target.value);
        const raw = e.target.value.replace(/[$,%\s]/g, "");
        const n = Number(raw);
        if (raw === "") onChange(undefined);
        else if (Number.isFinite(n)) onChange(kind === "pct" ? n / 100 : n);
        else onChange(e.target.value);
      }} />
  );
}

export function Inputs({ spec, saving, onSave, dirty, onDirty }: { dirty: boolean; onDirty: (dirty: boolean) => void; spec: Any; saving: boolean; onSave: (spec: Any) => void }) {
  const [draft, setDraft] = useState<Any>(spec);
  const [json, setJson] = useState<string | null>(null);
  const [jsonError, setJsonError] = useState("");
  useEffect(() => {
    if (!dirty) {
      setDraft(spec);
      setJson(null);
      setJsonError("");
    }
  }, [dirty, spec]);
  const save = () => {
    if (json === null) return onSave(draft);
    try {
      const parsed = JSON.parse(json);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return setJsonError("The deal file must be a JSON object.");
      setJsonError("");
      onSave(parsed);
    } catch {
      setJsonError("That is not valid JSON.");
    }
  };
  const button = <Btn disabled={saving} onClick={save}>{saving ? "Underwriting…" : "Save and underwrite"}</Btn>;
  return (
    <div className="space-y-6" onChangeCapture={() => onDirty(true)}>
      <div className="flex justify-between gap-3 flex-wrap items-center">
        <p className="text-sm text-muted-foreground">Percent fields are entered as percents. Blank optional fields use the model's documented defaults.</p>
        {button}
      </div>
      {json === null && GROUPS.map(([title, fields]) => (
        <Section key={title} title={title}>
          <div className="p-4 grid sm:grid-cols-2 lg:grid-cols-4 gap-3">
            {fields.map(([path, label, kind]) => (
              <label key={path} className="block"><span className="eyebrow block mb-1">{label}</span>
                <Input label={label} kind={kind} value={get(draft, path)} onChange={(v) => setDraft((d) => set(d, path, v))} />
              </label>
            ))}
          </div>
        </Section>
      ))}
      {json === null && TABLES.map(([path, title, columns, blank]) => {
        const items = get(draft, path);
        const rows: Any[] = Array.isArray(items) ? items : [];
        const write = (next: Any[]) => { onDirty(true); setDraft((d) => set(d, path, next)); };
        return (
          <Section key={path} title={title} action={<Btn variant="line" onClick={() => write([...rows, { ...blank }])}>Add row</Btn>}>
            <div className="overflow-auto">
              <table className="dt w-full">
                <thead><tr>{columns.map((c) => <th key={c[0]}>{c[1]}</th>)}<th /></tr></thead>
                <tbody>
                  {rows.map((row, i) => (
                    // Keyed by length so inputs reset cleanly after a removal.
                    <tr key={`${rows.length}-${i}`}>
                      {columns.map(([key, label, kind]) => (
                        <td key={key}><Input label={label} kind={kind} value={row?.[key]} onChange={(v) => write(rows.map((r, j) => (j === i ? set(r ?? {}, key, v) : r)))} /></td>
                      ))}
                      <td><button className="underline" onClick={() => write(rows.filter((_, j) => j !== i))}>Remove</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>
        );
      })}
      <Section title="Every assumption" kicker="Fees, growth, scenarios, sources, notes">
        <div className="p-4">
          <Btn variant="line" onClick={() => { if (json !== null && json !== JSON.stringify(draft, null, 2) && !confirm("Discard the changes in the deal file?")) return; setJsonError(""); setJson(json === null ? JSON.stringify(draft, null, 2) : null); }}>
            {json === null ? "Edit full deal file" : "Back to form (discard file edits)"}
          </Btn>
          {json !== null && <textarea className="field num mt-3 h-[520px]" aria-label="Deal file" value={json} onChange={(e) => setJson(e.target.value)} />}
          {jsonError && <p className="text-signal text-sm mt-2">{jsonError}</p>}
        </div>
      </Section>
      <div className="flex justify-end">{button}</div>
    </div>
  );
}
