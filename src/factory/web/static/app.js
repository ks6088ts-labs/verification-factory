// Progressive enhancement only: every page works without this file.
(() => {
  "use strict";

  const enhance = (root) => {
    for (const button of root.querySelectorAll("button[data-copy]")) button.hidden = !navigator.clipboard;
  };
  enhance(document);

  document.addEventListener("click", async (event) => {
    const copy = event.target.closest("button[data-copy]");
    if (copy) {
      const label = copy.textContent;
      try {
        await navigator.clipboard.writeText(copy.dataset.copy);
        copy.textContent = "Copied";
      } catch {
        copy.textContent = "Copy failed";
      }
      setTimeout(() => { copy.textContent = label; }, 1500);
    }
    const menu = document.querySelector(".account[open]");
    if (menu && !menu.contains(event.target)) menu.open = false;
  });
  document.addEventListener("keydown", (event) => {
    const menu = document.querySelector(".account[open]");
    if (event.key === "Escape" && menu) {
      menu.open = false;
      menu.querySelector("summary").focus();
    }
  });

  // Submit once. The server is idempotent where it matters; this avoids a confusing second request.
  document.addEventListener("submit", (event) => {
    const form = event.target;
    if (form.dataset.confirm && !confirm(form.dataset.confirm)) return event.preventDefault();
    if (form.dataset.sent) return event.preventDefault();
    form.dataset.sent = "1";
    for (const button of form.querySelectorAll("button")) button.setAttribute("aria-disabled", "true");
  });
  addEventListener("pageshow", (event) => { if (event.persisted) location.reload(); });

  // Automatic updates. #live declares data-refresh (seconds) and optionally data-watch (a JSON URL that is cheaper to
  // poll than the page) with data-state, the state the page was rendered from. The region is replaced only by a complete, valid answer; otherwise the page says it is stale.
  const region = () => document.getElementById("live");
  const status = document.getElementById("live-status");
  if (!region() || !status) return;
  const text = status.querySelector("[data-text]");
  const reload = status.querySelector("[data-reload]");
  let failures = 0;
  let timer = 0;
  let busy = false;

  const say = (message, { stale = false, offer = false } = {}) => {
    if (text.textContent !== message) text.textContent = message;
    status.classList.toggle("stale", stale);
    reload.hidden = !offer;
  };
  const editing = () => {
    const active = document.activeElement;
    if (region().contains(active) && active.matches("input, select, textarea")) return true;
    return [...region().querySelectorAll("input:not([type=hidden]), select, textarea")].some((field) =>
      field.tagName === "SELECT" ? field.dataset.touched
        : field.type === "checkbox" || field.type === "radio" ? field.checked !== field.defaultChecked
          : field.value !== field.defaultValue);
  };
  document.addEventListener("change", (event) => { if (event.target.tagName === "SELECT") event.target.dataset.touched = "1"; });

  const get = async (url, accept) => {
    const answer = await fetch(url, { headers: { accept }, cache: "no-store", redirect: "error", signal: AbortSignal.timeout(15000) });
    if (!answer.ok) throw new Error(String(answer.status));
    return answer;
  };
  const latestState = async (url) => {
    const run = await (await get(url, "application/json")).json();
    return [run.status, run.qualification, run.reason ?? "", run.state_version, Object.keys(run.steps).length].join("|");
  };
  const swap = async () => {
    const page = new DOMParser().parseFromString(await (await get(location.href, "text/html")).text(), "text/html");
    const next = page.getElementById("live");
    if (!next) throw new Error("no live region");
    if (editing()) return false;
    const open = new Set([...region().querySelectorAll("details[open]")].map((d) => d.dataset.key));
    for (const d of next.querySelectorAll("details")) if (open.has(d.dataset.key)) d.open = true;
    const focusId = region().contains(document.activeElement) ? document.activeElement.id : "";
    const look = (e) => `${e.className}|${e.textContent}`;
    const before = new Map([...region().querySelectorAll("[data-track]")].map((e) => {
      e.classList.remove("arrived");
      return [e.dataset.track, look(e)];
    }));
    // Purely visual: animate only what is new or different, not the whole page every few seconds.
    document.documentElement.classList.add("swapped");
    for (const e of next.querySelectorAll("[data-track]")) if (before.get(e.dataset.track) !== look(e)) e.classList.add("arrived");
    region().replaceWith(document.adoptNode(next));
    enhance(region());
    if (focusId) document.getElementById(focusId)?.focus({ preventScroll: true });
    return true;
  };

  const tick = async () => {
    clearTimeout(timer);
    if (busy) return;
    const { refresh, watch } = region().dataset;
    if (!refresh) return;
    if (document.hidden) return;
    busy = true;
    let current = true;
    try {
      if (!watch || (await latestState(watch)) !== region().dataset.state) current = await swap();
      failures = 0;
      if (!current) say("New results are available. Your input is kept until you reload.", { offer: true });
      else say(region().dataset.refresh ? "Updates automatically" : "Up to date");
    } catch {
      failures += 1;
      say("Automatic updates stopped working. This page may show old data.", { stale: true, offer: true });
    } finally {
      busy = false;
    }
    if (region().dataset.refresh) timer = setTimeout(tick, Number(refresh) * 1000 * Math.min(2 ** failures, 12));
  };
  reload.addEventListener("click", () => location.reload());
  document.addEventListener("visibilitychange", () => { if (!document.hidden) tick(); });
  tick();
})();
