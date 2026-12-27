import {appBase,demoBase,inDemo} from "@/lib/portfolio-mode";
import { ArrowUpRight, Landmark, LockKeyhole } from "lucide-react";
import { Link } from "wouter";
import "./door.css";

function Drawing() {
  return (
    <svg
      viewBox="0 0 620 580"
      className="w-full"
      fill="none"
      role="img"
      aria-label="Architectural elevation of a stepped apartment building"
    >
      <defs>
        <pattern id="grid" width="30" height="30" patternUnits="userSpaceOnUse">
          <path d="M30 0H0V30" stroke="#dac996" strokeOpacity=".12" />
        </pattern>
        <pattern id="hatch" width="5" height="5" patternUnits="userSpaceOnUse">
          <path d="M0 5L5 0" stroke="#c2ab78" opacity=".35" />
        </pattern>
      </defs>
      <rect width="620" height="580" fill="url(#grid)" />
      <circle cx="342" cy="234" r="174" stroke="#ab915a" opacity=".55" />
      <g stroke="#c7aa70" strokeWidth=".8">
        <path
          d="M18 505H610M27 512H587M44 104H593M297 33V550M76 64V540M543 86V540"
          opacity=".55"
        />
        {[
          [302, 76, 5, 9],
          [90, 170, 5, 7],
          [194, 261, 4, 5],
          [385, 356, 4, 3],
        ].map(([x, y, n, h], i) => {
          const width = n * 39,
            height = h * 45;
          return (
            <g key={i} transform={`translate(${x},${y})`}>
              <path fill="#201f1b" d={`M0 0h${width}v${height}H0z`} />
              <path fill="#201f1b" d={`M${width} 0l48 23v${height}l-48 -23z`} />
              <path
                fill="url(#hatch)"
                d={`M${width} 0l48 23v${height}l-48 -23z`}
              />
              {Array.from({ length: h }, (_, r) => (
                <g key={r} transform={`translate(0,${r * 45})`}>
                  <path
                    d={`M-5 0h${width + 10}l48 23v4l-48 -23H-5ZM${width + 5} 0v4`}
                    fill="#26241f"
                  />
                  {Array.from({ length: n }, (_, j) => (
                    <g key={j} transform={`translate(${j * 39},0)`}>
                      <path
                        d="M0 4V45M5 40V10H33V40ZM19 10V40M5 19H33"
                        fill={(j + r * 2 + i) % 7 === 2 ? "#665435" : "#171814"}
                      />
                      <path d="M0 31H39M0 34H39M8 31V45M16 31V45M24 31V45M32 31V45" />
                    </g>
                  ))}
                </g>
              ))}
            </g>
          );
        })}
        <path
          d="M53 481H385V505H53ZM67 481V505M105 481V505M143 481V505M181 481V505M219 481V505M257 481V505M295 481V505M333 481V505"
          fill="#24231e"
        />
        <path d="M36 105v400m-5-395 10-10m-10 410 10-10m35 35h467m-472 5 10-10m457 10 10-10" />
      </g>
    </svg>
  );
}
export function FrontDoor() {
  return (
    <main className="acq-entry">
      <header>
        <span className="font-display text-2xl">
          <span className="text-gold">◇ </span> ACQ<span className="text-gold">/4.0</span> LIHTC
        </span>
        <span className="flex gap-2 items-center">
          <LockKeyhole size={14} /> Private workspace
        </span>
      </header>
      <section>
        <article>
          <div className="flex gap-3 items-center font-mono uppercase tracking-[.18em] text-xs">
            <Landmark size={17} /> Affordable Housing Acquisitions
          </div>
          <h1>
            Tax credit
            <br />
            workbench<span className="text-[#967331]">.</span>
          </h1>
          <p>Underwrite 9% and 4% bond deals, test them against 66 compliance checks and hand your lender a live Excel model.</p>
          <div className="flex flex-wrap gap-4 mt-8 items-center">
            <Link className="acq-enter" href="/sign-in">
              Sign in <ArrowUpRight size={17} />
            </Link>
            <Link className="text-sm underline underline-offset-4" href="/sign-up">
              Create account
            </Link>
            <a className="text-sm underline underline-offset-4" target="_blank" rel="noopener" href={`${inDemo?demoBase:appBase}/guide`}>User Guide</a>
          </div>
          <div className="mt-7 text-xs text-muted-foreground">Practitioner reference only. Not legal, tax or financial advice.</div>
        </article>
        <figure>
          <Drawing />
          <figcaption>
            FIG. 01 &nbsp; / &nbsp; AFFORDABLE MULTIFAMILY <span>FRONT ELEVATION</span>
          </figcaption>
        </figure>
      </section>
    </main>
  );
}
