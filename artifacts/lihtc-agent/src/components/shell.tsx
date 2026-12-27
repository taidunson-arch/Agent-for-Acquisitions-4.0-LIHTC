import {ModeSwitch} from "./demo-mode";
import {appBase,demoBase,inDemo} from "@/lib/portfolio-mode";
import { useClerk, useUser } from "@clerk/react";
import { BookOpen, CircleHelp, Columns3, FolderInput, Landmark, LayoutGrid, ListFilter, Menu, PieChart, ShieldCheck, Users } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, useLocation } from "wouter";
import { cn } from "@/lib/utils";
import { useAccess } from "@/lib/identity";

const guide = `${inDemo ? demoBase : appBase}/guide`;
const topics: Record<string,string> = { "/":"start", "/pipeline":"pipeline", "/intake":"intake", "/buy-boxes":"buy-boxes", "/compare":"portfolio", "/concentration":"portfolio", "/committee":"committee", "/team":"team" };
const NAV = [
  { href: "/", label: "Command", icon: LayoutGrid },
  { href: "/pipeline", label: "Pipeline", icon: ListFilter },
  { href: "/compare", label: "Compare", icon: Columns3 },
  { href: "/concentration", label: "Concentration", icon: PieChart },
  { href: "/buy-boxes", label: "Buy Boxes", icon: ShieldCheck },
  { href: "/intake", label: "Deal package", icon: FolderInput },
  { href: "/committee", label: "Committee", icon: Landmark },
  { href: "/team", label: "Team", icon: Users },
];

export function PageHead({ kicker, title, action }: { kicker: string; title: string; action?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 mb-6 pb-3 border-b-2 border-ink">
      <div>
        <div className="eyebrow">{kicker}</div>
        <h1 className="font-display text-3xl md:text-4xl mt-1">{title}</h1>
      </div>
      {action}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [loc] = useLocation();
  const [open, setOpen] = useState(false);
  const { signOut } = useClerk();
  const { user } = useUser();
  const { role, canEdit, isAdmin, isViewer } = useAccess();
  const nav = NAV.filter((n) => {
    if (isViewer) return n.href === "/" || n.href === "/pipeline";
    if (inDemo && n.href === "/team") return false;
    if (n.href === "/intake") return canEdit;
    if (n.href === "/buy-boxes" || n.href === "/team") return isAdmin;
    return true;
  });
  return (
    <div className="min-h-[100dvh] flex bg-background">
      <aside className={cn("fixed md:sticky top-0 z-40 h-[100dvh] w-56 shrink-0 bg-sidebar text-sidebar-foreground flex flex-col border-r border-sidebar-border transition-transform md:translate-x-0", open ? "translate-x-0" : "-translate-x-full")}>
        <div className="px-5 pt-6 pb-5 border-b border-sidebar-border">
          <div className="font-display text-2xl text-sidebar-accent-foreground">
            ACQ<span className="text-gold">/4.0</span>
          </div>
          <div className="eyebrow !text-gold mt-1.5">LIHTC Acquisitions</div>
        </div>
        <nav className="flex-1 py-3 overflow-auto">
          {nav.map((n, i) => {
            const active = n.href === "/" ? loc === "/" : loc.startsWith(n.href) || (n.href === "/pipeline" && loc.startsWith("/deals"));
            return (
              <Link key={n.href} href={n.href} onClick={() => setOpen(false)}
                className={cn("flex items-center gap-3 px-5 py-2.5 text-[12px] font-mono uppercase tracking-[0.12em] border-l-[3px]", active ? "text-gold bg-sidebar-accent border-gold" : "border-transparent text-sidebar-foreground/70 hover:text-sidebar-accent-foreground")}>
                <span className="text-[10px] opacity-50">0{i + 1}</span>
                <n.icon className="h-3.5 w-3.5" />
                {n.label}
              </Link>
            );
          })}
          <a href={guide} target="_blank" rel="noopener" className="flex gap-3 items-center mt-2 border-t border-sidebar-border px-5 py-3 text-sm text-sidebar-accent-foreground hover:bg-sidebar-accent"><BookOpen size={17}/>User Guide</a>
        </nav>
        <div className="p-5 border-t border-sidebar-border">
          {!inDemo && <div className="hidden md:block mb-4 text-gold [&_a]:border-gold/50 [&_a:hover]:bg-sidebar-accent"><ModeSwitch/></div>}
          <div className="eyebrow !text-sidebar-foreground/60 truncate">{user?.primaryEmailAddress?.emailAddress}</div>
          <div className="eyebrow !text-gold mb-2">{role}</div>
          <button className="underline text-sm underline-offset-4" onClick={() => signOut({ redirectUrl: import.meta.env.BASE_URL })}>Sign out</button>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-ink/50 md:hidden" onClick={() => setOpen(false)} />}
      <div className="flex-1 min-w-0">
        {inDemo && <ModeSwitch/>}
        <div className="flex justify-between items-center md:hidden pr-4">
        <button aria-label="Open menu" className="md:hidden m-3 p-2 border border-ink" onClick={() => setOpen(true)}>
          <Menu className="h-4 w-4" />
        </button>
        {!inDemo && <ModeSwitch/>}
        </div>
        <main className="p-4 md:p-8 max-w-[1240px]">
          <a className="flex items-center gap-1.5 w-fit ml-auto mb-3 text-sm underline underline-offset-4 print:hidden" href={`${guide}#${loc.startsWith("/deals/") ? "underwrite" : topics[loc] ?? "help"}`} target="_blank" rel="noopener"><CircleHelp size={15}/>Help for this screen</a>
          {children}</main>
      </div>
    </div>
  );
}
