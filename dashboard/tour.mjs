export function createTour({steps, total = steps.length, capture, apply, restore}) {
  const strip = document.getElementById("tour-strip");
  const dock = strip.parentElement;
  const home = dock.parentElement;
  const mapFrame = dock.nextElementSibling;
  const launch = document.getElementById("start-tour");
  const guide = document.getElementById("guide-tour");
  const back = document.getElementById("tour-back");
  const next = document.getElementById("tour-next");
  const close = document.getElementById("tour-close");
  const progress = document.getElementById("tour-progress");
  const caption = document.getElementById("tour-caption");
  let saved, index = 0, request = 0;

  async function show(position) {
    if (position < 0 || position >= steps.length) return;
    const version = ++request;
    index = position;
    const step = steps[position];
    const parent = step.section ? document.getElementById(step.section) : home;
    const focus = document.activeElement;
    if (dock.parentElement !== parent) {
      if (parent === home) home.insertBefore(dock, mapFrame);
      else parent.prepend(dock);
      if (strip.contains(focus)) focus.focus({preventScroll: true});
    }
    progress.textContent = `${position + 1} of ${total}`;
    back.setAttribute("aria-disabled", String(position === 0));
    next.setAttribute("aria-disabled", String(position === steps.length - 1));
    caption.textContent = "";
    try {
      const text = await apply(step, () => version === request);
      if (version === request) {
        caption.textContent = step.demo === "mccully"
          ? text.replace(/^Closing it would cost /, "Closing McCully Branch would cost ")
          : text;
      }
    } catch (error) {
      if (version === request) caption.textContent = error.message;
    }
  }

  function start() {
    if (saved) return;
    saved = capture();
    if (!document.getElementById("first-visit-guide").hidden) document.getElementById("dismiss-guide").click();
    strip.hidden = false;
    launch.setAttribute("aria-expanded", "true");
    show(0);
    next.focus({preventScroll: true});
  }

  function finish() {
    if (!saved) return;
    request++;
    const initial = saved;
    saved = undefined;
    strip.hidden = true;
    if (dock.parentElement !== home) home.insertBefore(dock, mapFrame);
    launch.setAttribute("aria-expanded", "false");
    restore(initial);
    launch.focus({preventScroll: true});
  }

  launch.addEventListener("click", () => saved ? finish() : start());
  guide.addEventListener("click", start);
  back.addEventListener("click", () => show(index - 1));
  next.addEventListener("click", () => show(index + 1));
  close.addEventListener("click", finish);
  document.addEventListener("keydown", event => {
    if (!saved || event.defaultPrevented || event.altKey || event.metaKey || event.ctrlKey) return;
    if (event.key === "Escape") finish();
    else if (["ArrowLeft", "ArrowRight"].includes(event.key) &&
      !event.target.closest?.("input, select, textarea, [contenteditable], .branch-pin")) {
      show(index + (event.key === "ArrowRight" ? 1 : -1));
    } else return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
  return {get active() { return !!saved; }, finish};
}
