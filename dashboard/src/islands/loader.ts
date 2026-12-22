// The only script the page loads. Nothing is requested before the first contentful paint; each chart's code is fetched and hydrated when the chart
// scrolls into view or is first touched, clicked or focused, whichever comes first.
type Mount = (el: Element, props: never) => void;
const islands: Record<string, () => Promise<{ default: Mount }>> = {
  curves: () => import("./curves"),
  map: () => import("./map"),
  grid: () => import("./grid"),
};
const INTENT = ["pointerdown", "pointerover", "focusin", "click"] as const;

function prepare(el: HTMLElement) {
  const name = el.dataset.island!;
  let started = false;
  let clicked: HTMLElement | null = null;

  async function hydrate() {
    if (started) return;
    started = true;
    observer.disconnect();
    const { default: mount } = await islands[name]();
    mount(el, JSON.parse(document.getElementById(`props-${name}`)!.textContent!) as never);
    for (const type of INTENT) el.removeEventListener(type, onIntent, true);
    el.dataset.hydrated = "true";
    performance.mark(`island:${name}`);
    // replay what happened while the code was loading
    const focused = document.activeElement;
    if (focused instanceof HTMLElement && el.contains(focused)) {
      focused.blur();
      focused.focus();
    }
    clicked?.click();
  }

  function onIntent(event: Event) {
    if (event.type === "click") clicked = (event.target as Element).closest("button");
    void hydrate();
  }

  const observer = new IntersectionObserver((entries) => entries.some((e) => e.isIntersecting) && void hydrate());
  observer.observe(el);
  for (const type of INTENT) el.addEventListener(type, onIntent, true);
}

// Nothing is requested before the browser has reported the first contentful paint: the observer is buffered, so an entry that
// already exists is delivered too. Without the Performance API, a frame callback and a timeout after it stand in.
function afterFirstPaint(run: () => void) {
  if (typeof PerformanceObserver === "undefined" || !PerformanceObserver.supportedEntryTypes?.includes("paint")) {
    requestAnimationFrame(() => setTimeout(run, 0));
    return;
  }
  new PerformanceObserver((list, observer) => {
    if (!list.getEntriesByName("first-contentful-paint").length) return;
    observer.disconnect();
    run();
  }).observe({ type: "paint", buffered: true });
}

afterFirstPaint(() => document.querySelectorAll<HTMLElement>("[data-island]").forEach(prepare));
