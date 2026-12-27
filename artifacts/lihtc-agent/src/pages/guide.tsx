import { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, Download, Search, X } from "lucide-react";
import { appBase, demoBase, inDemo } from "@/lib/portfolio-mode";
import data from "./guide.json";

const chapters = data as [string, string, string, [string, string][]][];
const indexFromHash = () =>
  Math.max(
    0,
    chapters.findIndex(([key]) => location.hash === `#${key}`),
  );
export default function Guide() {
  const [current, setCurrent] = useState(indexFromHash);
  const [query, setQuery] = useState("");
  useEffect(() => {
    document.title = "User Guide | ACQ/4.0 LIHTC";
    const navigate = () => {
      setCurrent(indexFromHash());
      setQuery("");
      window.scrollTo(0, 0);
    };
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  const terms = query.trim().toLowerCase().split(/\s+/);
  const matches = chapters
    .map(([key, title, sub, steps], i) => ({ key, title, i, sub, steps }))
    .filter((c) =>
      terms.every((term) =>
        [c.title, c.sub, ...c.steps.flat()]
          .join(" ")
          .toLowerCase()
          .includes(term),
      ),
    );
  const active = matches.find((c) => c.i === current) ?? matches[0];
  const choose = (i: number) => {
    setCurrent(i);
    setQuery("");
    location.hash = chapters[i][0];
    window.scrollTo(0, 0);
  };
  return (
    <div className="min-h-screen bg-background text-ink">
      <header className="bg-sidebar text-sidebar-foreground">
        <div className="max-w-6xl mx-auto flex items-center justify-between p-5 md:px-10">
          <a
            className="font-display text-xl"
            href={(inDemo ? demoBase : appBase) + "/"}
          >
            ACQ<span className="text-gold">/4.0</span>{" "}
            <span className="hidden sm:inline text-sm ml-2">
              LIHTC Acquisitions
            </span>
          </a>
          <a
            className="flex gap-2 items-center text-sm underline underline-offset-4"
            href={(inDemo ? demoBase : appBase) + "/"}
          >
            <ArrowLeft size={15} />
            {inDemo ? "Back to demo" : "Back to app"}
          </a>
        </div>
      </header>
      <main className="max-w-6xl mx-auto p-5 md:px-10 md:py-9">
        <div className="flex flex-wrap gap-4 items-center justify-between border-b-2 border-ink pb-5">
          <h1 className="font-display text-4xl">User Guide</h1>
          <a
            href={`${appBase}/LIHTC-User-Guide.pdf`}
            download
            className="inline-flex items-center gap-2 bg-ink text-card px-4 py-2.5 text-sm"
          >
            <Download size={16} />
            Download PDF
          </a>
        </div>
        <div className="grid md:grid-cols-[265px_1fr] gap-6 md:gap-10 mt-6">
          <aside>
            <div className="relative flex items-center mb-3">
              <Search className="absolute left-3" size={16} />
              <input
                aria-label="Search guide"
                className="field !px-9"
                value={query}
                placeholder="Search guide"
                onChange={(e) => setQuery(e.target.value)}
              />
              {query && (
                <button
                  aria-label="Clear search"
                  className="absolute right-3"
                  onClick={() => setQuery("")}
                >
                  <X size={16} />
                </button>
              )}
            </div>
            <nav aria-label="Guide chapters" className="hidden md:block">
              {matches.map((c) => (
                <button
                  key={c.key}
                  aria-current={active === c ? "page" : undefined}
                  className={`flex gap-3 items-center w-full text-left text-sm px-3 py-2.5 border-b border-ink/15 ${active === c ? "bg-ink text-card" : "hover:bg-muted"}`}
                  onClick={() => choose(c.i)}
                >
                  <span className="font-mono text-xs opacity-75">
                    {String(c.i + 1).padStart(2, "0")}
                  </span>
                  {c.title}
                </button>
              ))}
            </nav>
            {active && (
              <select
                aria-label="Choose chapter"
                className="field md:!hidden"
                value={active.i}
                onChange={(e) => choose(Number(e.target.value))}
              >
                {matches.map((c) => (
                  <option key={c.key} value={c.i}>
                    {c.i + 1}. {c.title}
                  </option>
                ))}
              </select>
            )}
            {query && (
              <p role="status" className="mt-3 text-sm">
                {matches.length
                  ? `${matches.length} matching chapters`
                  : "No matching chapters. Try “Excel” or “approval”."}
              </p>
            )}
          </aside>
          {active && (
            <article>
              <div className="eyebrow">
                Chapter {active.i + 1} / {chapters.length}
              </div>
              <h2 className="font-display text-3xl mt-2">{active.title}</h2>
              <p className="mt-2 mb-6 text-muted-foreground">{active.sub}</p>
              {active.steps.map(([title, body], i) => (
                <section
                  key={title}
                  className="flex gap-4 py-5 border-t border-ink/20"
                >
                  <span className="text-sm font-mono text-muted-foreground mt-1">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <div>
                    <h3 className="font-semibold mb-1">{title}</h3>
                    <p className="leading-relaxed text-[15px]">{body}</p>
                  </div>
                </section>
              ))}
              <div className="flex flex-wrap justify-between gap-4 pt-5 border-t border-ink text-sm font-medium">
                {[active.i - 1, active.i + 1].map(
                  (i) =>
                    chapters[i] && (
                      <button
                        key={i}
                        className="flex gap-2 items-center hover:underline"
                        onClick={() => choose(i)}
                      >
                        {i < active.i ? <ArrowLeft size={16} /> : null}
                        {chapters[i][1]}
                        {i > active.i ? <ArrowRight size={16} /> : null}
                      </button>
                    ),
                )}
              </div>
            </article>
          )}
        </div>
      </main>
    </div>
  );
}
