// The ring of the live brew, from the approved design: one arc for each pour, as long as its
// water, filling as it pours, with a coffee bean at the tip.

import type { ReactNode } from "react";

export interface RingProps {
  /** Each pour's water, and how much of it has poured, in ml. */
  parts: { ml: number; poured: number }[];
  /** True before the first water, while the machine grinds or gets ready. */
  busy: boolean;
  children: ReactNode;
}

const WIDTH = 620;
const HEIGHT = 760;
const STEPS = 720;
const GAP = 74; // between two pours: the round ends take some of it

// The oval, as points with the length walked to each: an arc's length is then its water.
const points = Array.from({ length: STEPS + 1 }, (_, step) => {
  const angle = (step / STEPS) * 2 * Math.PI;
  return { x: 310 + 290 * Math.sin(angle), y: 380 - 360 * Math.cos(angle), at: 0 };
});
for (let step = 1; step <= STEPS; step += 1) {
  const [before, here] = [points[step - 1]!, points[step]!];
  here.at = before.at + Math.hypot(here.x - before.x, here.y - before.y);
}
const ROUND = points[STEPS]!.at;

const walked = (at: number) => points.find((point) => point.at >= at) ?? points[STEPS]!;

function arc(from: number, to: number): string {
  const inside = points.filter((point) => point.at >= from && point.at <= to);
  return `M${inside.map(({ x, y }) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}`;
}

/** Each pour's arc and the part of it that has poured, and where the water has got to. */
function layout(parts: RingProps["parts"]) {
  const gap = parts.length > 1 ? GAP : 0;
  const total = parts.reduce((sum, { ml }) => sum + ml, 0) || 1;
  const perMl = (ROUND - gap * parts.length) / total;
  const arcs: { track: string; fill: string }[] = [];
  let from = gap / 2;
  let tip: number | undefined;
  for (const { ml, poured } of parts) {
    if (poured > 0) tip = from + poured * perMl;
    arcs.push({
      track: arc(from, from + ml * perMl),
      fill: poured > 0 ? arc(from, from + poured * perMl) : "",
    });
    from += ml * perMl + gap;
  }
  return { arcs, bean: tip === undefined ? undefined : walked(tip) };
}

export function Ring({ parts, busy, children }: RingProps) {
  const { arcs, bean } = layout(parts);
  return (
    <div className="relative mx-auto aspect-620/760 h-[min(416px,52dvh)] max-w-full [container-type:size]">
      <svg
        aria-hidden="true"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        fill="none"
        strokeLinecap="round"
        strokeLinejoin="round"
        className="absolute inset-0 size-full overflow-visible"
      >
        {arcs.map(({ track, fill }, pour) => (
          // oxlint-disable-next-line react/no-array-index-key -- the pours never change order
          <g key={pour}>
            <path
              d={track}
              strokeWidth="12"
              className={busy ? "stroke-border motion-safe:animate-pulse" : "stroke-border"}
            />
            {fill && (
              <>
                <path d={fill} strokeWidth="34" className="stroke-primary opacity-20" />
                <path d={fill} strokeWidth="14" className="stroke-primary" />
              </>
            )}
          </g>
        ))}
        {bean && (
          <g transform={`translate(${bean.x.toFixed(1)} ${bean.y.toFixed(1)}) rotate(24)`}>
            <ellipse rx="25" ry="33" fill="#7e4a2d" stroke="#100d0b" strokeWidth="5" />
            <path d="M3-28C-9-10 10 8-3 28" stroke="#2a130a" strokeWidth="5" />
          </g>
        )}
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center gap-[1.4cqh] px-[14cqw] text-center">
        {children}
      </div>
    </div>
  );
}
