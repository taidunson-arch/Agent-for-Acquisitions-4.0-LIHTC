import { useQueryClient } from "@tanstack/react-query";
import { getGetTeamQueryKey, useGetTeam, useSetMember, type MemberInput } from "@workspace/api-client-react";
import { useState } from "react";
import { PageHead } from "@/components/shell";
import { Btn, ErrorState, Section, Sk } from "@/components/ui-kit";
import { useToast } from "@/hooks/use-toast";
import { errorText } from "@/lib/fmt";
import { useAccess } from "@/lib/identity";

const ROLES: [MemberInput["role"], string][] = [
  ["viewer", "Viewer: sees pipeline figures"],
  ["analyst", "Analyst: underwrites and submits"],
  ["reviewer", "Reviewer: recommends or returns"],
  ["approver", "Approver: approves and closes"],
  ["admin", "Admin: manages team, buy boxes, deletions"],
];

export default function Team() {
  const q = useGetTeam();
  const save = useSetMember();
  const client = useQueryClient();
  const { toast } = useToast();
  const me = useAccess();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<MemberInput["role"]>("analyst");
  const set = (data: MemberInput, done?: () => void) =>
    save.mutate({ data }, {
      onSuccess: () => { client.invalidateQueries({ queryKey: getGetTeamQueryKey() }); done?.(); },
      onError: (e) => toast({ title: errorText(e), variant: "destructive" }),
    });
  if (q.isLoading) return <Sk className="h-64" />;
  if (q.isError || !q.data) return <ErrorState onRetry={() => q.refetch()} />;
  return (
    <>
      <PageHead kicker="Operations" title="Team access" />
      <Section title="Add a team member" className="mb-6">
        <form className="p-4 flex flex-wrap gap-2 items-center" onSubmit={(e) => { e.preventDefault(); set({ email: email.trim(), role }, () => setEmail("")); }}>
          <input className="field !w-72" type="email" required aria-label="Email" placeholder="colleague@yourfirm.com" value={email} onChange={(e) => setEmail(e.target.value)} />
          <select className="field !w-auto" aria-label="Role" value={role} onChange={(e) => setRole(e.target.value as MemberInput["role"])}>
            {ROLES.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
          </select>
          <Btn type="submit" disabled={save.isPending}>Add member</Btn>
        </form>
        <p className="px-4 pb-4 text-xs text-muted-foreground">No invitation email is sent. Ask them to create an account with this exact email.</p>
      </Section>
      <Section title="Members" className="mb-6">
        <div className="overflow-auto">
          <table className="dt w-full">
            <thead><tr><th>Email</th><th>Signed in yet</th><th>Role</th></tr></thead>
            <tbody>
              {q.data.members.map((m) => (
                <tr key={m.id}>
                  <td>{m.email}</td>
                  <td>{m.active ? "Yes" : "Not yet"}</td>
                  <td>
                    <select className="field !w-auto !py-1" aria-label={`Role for ${m.email}`} value={m.role} disabled={m.email === me.email || save.isPending}
                      onChange={(e) => set({ email: m.email, role: e.target.value as MemberInput["role"] })}>
                      {ROLES.map(([v]) => <option key={v} value={v}>{v}</option>)}
                      <option value="removed">removed</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
      <Section title="Recent activity">
        <div className="overflow-auto">
          <table className="dt w-full">
            <thead><tr><th>When</th><th>Who</th><th>Action</th><th>Result</th></tr></thead>
            <tbody>
              {q.data.activity.map((a) => (
                <tr key={a.id}><td>{new Date(a.at).toLocaleString()}</td><td>{a.actor}</td><td>{a.action.replace(/[0-9a-f-]{36}/, "…")}</td><td>{a.details}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Section>
    </>
  );
}
