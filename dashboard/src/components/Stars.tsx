// Stars in the colours of alejandro-varela.vercel.app, only where there is no content: beside the title, and in the side
// margins of wide screens (globals.css clips the page layer to those margins). "x y radius" each.
// Page layer: a 1440 x 900 px tile, repeated down the page.
const CREAM = "303 656 1.5,1176 218 1.7,1329 620 2,479 137 1.6,1309 49 1.8,479 479 1.5,743 454 1.7,112 366 2,1274 802 1.6,2 555 1.8,917 830 1.5,75 692 1.7,991 804 2,1277 503 1.6,911 785 1.8,1362 434 1.5,292 651 1.7,1381 23 2,156 76 1.6,572 375 1.8,14 130 1.7,31 420 2,18 700 1.5,1424 230 1.8,1409 520 1.6,1428 790 2";
const GOLD = "0 829 2,831 821 1.6,741 149 1.8,1264 100 1.5,1067 440 1.7,1028 448 2,1044 381 1.6,37 269 1.8,871 851 1.5,25 280 1.8,1418 660 1.7";
const BRIGHT = "22 60 2.8,120 370 2.5,34 610 3,90 830 2.6,1415 110 3,1330 330 2.5,1426 410 2.8,1360 720 2.5";
// Title strip: x and y in % of the strip.
const TOP = { c: "8 30 1.7,19 76 1.5,33 14 2,47 58 1.6,90 66 2", y: "55 88 1.5", b: "41 36 2.5,77 40 3,96 20 2.6" };

const dots = (list: string, className: string) => (
  <g className={className}>
    {list.split(",").map((d) => {
      const [x, y, r] = d.split(" ");
      return <circle key={d} cx={`${x}%`} cy={`${y}%`} r={r} />;
    })}
  </g>
);

// one path per radius: a zero-length stroke with round caps draws a dot, in far fewer bytes than a circle each
const paths = (list: string, className: string) => {
  const d: Record<string, string> = {};
  for (const [x, y, r] of list.split(",").map((s) => s.split(" "))) d[r] = `${d[r] ?? ""}M${x} ${y}h0`;
  return (
    <g className={className}>
      {Object.entries(d).map(([r, path]) => <path key={r} d={path} strokeWidth={2 * Number(r)} />)}
    </g>
  );
};

const tile = { patternUnits: "userSpaceOnUse", width: 1440, height: 900 } as const;

export default function Stars() {
  return (
    <svg className="sky" aria-hidden="true">
      <pattern id="still" {...tile}>
        {paths(CREAM, "c")}
        {paths(BRIGHT, "b")}
      </pattern>
      <pattern id="gold" {...tile}>{paths(GOLD, "y")}</pattern>
      <rect width="100%" height="100%" fill="url(#still)" />
      <rect className="twinkle" width="100%" height="100%" fill="url(#gold)" />
    </svg>
  );
}

export function TitleStars() {
  return (
    <svg className="title-sky" aria-hidden="true">
      {dots(TOP.c, "c")}
      {dots(TOP.b, "b")}
      <g className="twinkle">{dots(TOP.y, "y")}</g>
    </svg>
  );
}
