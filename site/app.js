"use strict";
(() => {
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const data = JSON.parse($("#data").textContent);
  const strings = JSON.parse($("#strings").textContent);
  const t = (key, values = {}) => strings[key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
  const value = (name) => $(`input[name="${name}"]:checked`).value;

  // Text always goes through textContent, so data can never become markup.
  const el = (tag, className, ...children) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...children);
    return node;
  };
  const ICON = { ok: "✓ ", ng: "✕ ", unk: "? " };
  const mark = (kind, text) => el("span", `mark ${kind}`, ICON[kind] + text);
  const line = (kind, text, label = t(kind)) => el("li", "", mark(kind, label), ` ${text}`);
  const show = (id, ...children) => $(id).replaceChildren(...children);

  /* One choice, one view: tabs with arrow keys. Without JavaScript every view stays visible. */
  $$("[data-picker]").forEach((picker) => {
    const picks = $$(".pick", picker);
    const views = picks.map((pick) => $(pick.getAttribute("href")));
    $$(".picks", picker).forEach((list) => list.setAttribute("role", "tablist"));
    const select = (index, focus) => {
      picks.forEach((pick, i) => {
        pick.setAttribute("aria-selected", String(i === index));
        pick.tabIndex = i === index ? 0 : -1;
        views[i].hidden = i !== index;
      });
      if (focus) picks[index].focus();
    };
    picks.forEach((pick, index) => {
      pick.setAttribute("role", "tab");
      pick.id = `tab-${views[index].id}`;
      pick.setAttribute("aria-controls", views[index].id);
      views[index].setAttribute("role", "tabpanel");
      views[index].setAttribute("aria-labelledby", pick.id);
      pick.addEventListener("click", (event) => { event.preventDefault(); select(index); });
      pick.addEventListener("keydown", (event) => {
        const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
        if (event.key === " ") { event.preventDefault(); select(index); }
        if (step) { event.preventDefault(); select((index + step + picks.length) % picks.length, true); }
      });
    });
    const open = () => { const i = views.findIndex((view) => `#${view.id}` === location.hash); if (i >= 0) select(i); };
    select(0);
    open();
    addEventListener("hashchange", open);
  });

  /* Glossary terms: a short explanation in place. The link still leads to the glossary. */
  const tip = el("div");
  tip.id = "tip";
  tip.setAttribute("role", "tooltip");
  tip.hidden = true;
  document.body.append(tip);
  const hide = () => { tip.hidden = true; $$("[aria-describedby=tip]").forEach((a) => a.removeAttribute("aria-describedby")); };
  $$("a.term").forEach((term) => {
    const open = () => {
      hide();
      tip.textContent = $("dd", $(term.getAttribute("href"))).textContent;
      tip.hidden = false;
      term.setAttribute("aria-describedby", "tip");
      const box = term.getBoundingClientRect();
      tip.style.left = `${Math.max(8, Math.min(box.left, document.documentElement.clientWidth - tip.offsetWidth - 8)) + scrollX}px`;
      const above = box.top - tip.offsetHeight - 6;
      tip.style.top = `${(above > 0 ? above : box.bottom + 6) + scrollY}px`;
    };
    term.addEventListener("mouseenter", open);
    term.addEventListener("focus", open);
    term.addEventListener("mouseleave", hide);
    term.addEventListener("blur", hide);
  });
  addEventListener("keydown", (event) => { if (event.key === "Escape") hide(); });

  /* Search and category filters. */
  $$("[data-filter]").forEach((box) => {
    const target = $(box.dataset.filter);
    const rows = $$(target.dataset.rows, target);
    const search = $("input", box);
    const chips = $$(".chip", box);
    const count = $(".count", box);
    let group = "";
    const apply = () => {
      const words = (search ? search.value : "").normalize("NFKC").toLowerCase().trim().split(/\s+/);
      let shown = 0;
      rows.forEach((row) => {
        const text = row.textContent.normalize("NFKC").toLowerCase();
        row.hidden = !((!group || row.dataset.group === group) && words.every((word) => text.includes(word)));
        if (!row.hidden) shown += 1;
      });
      count.textContent = t("count", { shown, total: rows.length });
    };
    chips.forEach((chip) => chip.addEventListener("click", () => {
      group = chip.dataset.group;
      chips.forEach((other) => other.setAttribute("aria-pressed", String(other === chip)));
      apply();
    }));
    if (search) search.addEventListener("input", apply);
    apply();
  });

  const watch = (id, draw) => { $(id).addEventListener("input", draw); draw(); };

  /* The same recorded responses, judged with two settings files. */
  watch("#sim-settings", () => {
    const own = value("set") === "own";
    const { cases, total } = data.settings;
    const passed = own ? data.settings.own : data.settings.default;
    const cells = el("div", "cells", ...cases.map(([id, a, b]) => mark((own ? a : b) ? "ok" : "ng", id)));
    show("#out-settings",
      el("p", "", t("settings_expected", { name: own ? "Sato Hana" : "Hana Sato" })),
      mark(passed === total ? "ok" : "ng", t("settings_result", { passed, total })), cells,
      el("p", "", t(own ? "settings_own" : "settings_default")));
  });

  /* Truncation: how many characters survive was measured by running the gateway builds for every length. */
  watch("#sim-cut", () => {
    const build = value("cut");
    const length = Number($("#cut-length").value);
    const kept = data.truncation.kept[build][length - 1];
    const text = strings.cut_text.repeat(9).slice(0, length);
    $("#cut-length-out").textContent = t("chars", { n: length });
    const body = el("p", "text-cut", text.slice(0, kept));
    if (kept < length) body.append(el("s", "", text.slice(kept)));
    show("#out-cut", el("p", "", t("cut_kept", { length, kept })), body, el("ul", "",
      line("ok", t("cut_format")), line(kept < length ? "ng" : "ok", kept < length ? t("cut_lost", { n: length - kept }) : t("cut_whole"))));
  });

  /* Drill: backlog over time, computed by the repository's simulator. */
  const chart = (run) => {
    const [W, H, L, R, T, B] = [820, 300, 62, 16, 26, 40];
    const end = 170;
    const top = Math.max(5000, Math.ceil(run.peak / 2000) * 2000);
    const x = (s) => L + ((W - L - R) * Math.min(s, end)) / end;
    const y = (n) => T + (H - T - B) * (1 - n / top);
    const NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("class", "chart");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", t("drill_chart", { peak: run.peak.toLocaleString() }));
    const add = (tag, attributes, text) => {
      const node = document.createElementNS(NS, tag);
      Object.entries(attributes).forEach(([name, v]) => node.setAttribute(name, v));
      if (text !== undefined) node.textContent = text;
      svg.append(node);
    };
    for (let n = 0; n <= top; n += top / 4) {
      add("line", { x1: L, x2: W - R, y1: y(n), y2: y(n), style: "stroke:var(--line)" });
      add("text", { x: L - 8, y: y(n) + 5, "text-anchor": "end" }, Math.round(n).toLocaleString());
    }
    add("rect", { x: x(run.fault), y: T, width: x(run.resumed) - x(run.fault), height: H - T - B, style: "fill:var(--ng-soft)" });
    add("text", { x: x(run.fault) + 4, y: T - 8 }, t("drill_down"));
    const limit = run.input_end + data.drills.limit_s;
    [[run.input_end, "var(--sub)", t("drill_input_end")], [limit, "var(--ng)", t("drill_limit")]].forEach(([s, color, label]) => {
      add("line", { x1: x(s), x2: x(s), y1: T, y2: H - B, style: `stroke:${color};stroke-width:2;stroke-dasharray:5 4` });
      add("text", { x: x(s) + 5, y: T + 14 }, label);
    });
    add("polyline", { points: run.points.map(([s, n]) => `${x(s).toFixed(1)},${y(n).toFixed(1)}`).join(" "), style: "fill:none;stroke:var(--people);stroke-width:3.5" });
    [0, 30, 60, 90, 120, 150].forEach((s) => add("text", { x: x(s), y: H - 16, "text-anchor": "middle" }, t("seconds", { n: s })));
    return svg;
  };
  watch("#sim-drill", () => {
    const scenario = value("drill");
    const surge = scenario === "surge_during_fallback";
    const load = $("#drill-load");
    load.disabled = !surge;
    const intensity = surge ? Number(load.value).toFixed(1) : "1.0";
    $("#drill-load-out").textContent = t("times", { n: intensity });
    const run = data.drills.banks[value("bank")].runs[`${scenario}@${intensity}`];
    const limit = data.drills.limit_s;
    show("#out-drill", mark(run.passed ? "ok" : "ng", t(run.passed ? "drill_pass" : "drill_fail")), chart(run), el("ul", "",
      line(run.resume <= limit ? "ok" : "ng", t("drill_resume", { n: run.resume, limit })),
      line(run.clear <= limit ? "ok" : "ng", t("drill_clear", { n: run.clear, limit })),
      line("ok", t("drill_count", { offered: run.offered.toLocaleString(), peak: run.peak.toLocaleString() }))));
  });

  /* Readiness: every combination was judged by verigate. */
  const KIND = { Ready: "ok", NotReady: "ng", Unknown: "unk" };
  const setReady = (states) => [...states].forEach((state, i) => { $(`input[name="${["rt", "rr", "rd", "rv", "rf", "rq"][i]}"][value="${state}"]`).checked = true; });
  const ready = () => {
    const states = ["rt", "rr", "rd", "rv", "rf"].map(value).join("");
    const required = value("rq") === "f" ? "fixed" : "first";
    const [status, reasons] = data.readiness[`${required}:${states}`];
    const trap = status === "Ready" && value("rr") === "u";
    show("#out-ready", el("p", "", `${t("ready_state")} `, mark(KIND[status], status)), el("ul", "",
      ...(reasons.length ? reasons.map((reason) => {
        const [what, why] = reason.split(":");
        return line(why === "FAILED" ? "ng" : "unk", `${t(`need_${what}`)}: ${t(`why_${why}`)}`);
      }) : [line("ok", t("ready_none"))]),
      ...(trap ? [line("ng", t("ready_trap"))] : [])),
      el("p", "", t(status === "Ready" ? (trap ? "ready_accepts_wrong" : "ready_accepts") : "ready_refuses")));
  };
  $$("[data-ready]").forEach((button) => button.addEventListener("click", () => { setReady(button.dataset.ready); ready(); }));
  watch("#sim-ready", ready);

  /* Monitoring: the options come from the monitor's own function. */
  watch("#sim-monitor", () => {
    const seconds = Number($("#mon-time").value);
    const past = seconds >= 60;
    const rule = data.monitoring.find((entry) => entry.rule === value("mon"));
    $("#mon-time-out").textContent = t("seconds", { n: seconds });
    show("#out-monitor", el("p", "", mark(rule.severity === "Hold" ? "ng" : "unk", rule.severity), ` ${rule.rule}. ${t("mon_stopped")} ${t(past ? "mon_past" : "mon_before")}`),
      el("ul", "", ...rule[past ? "after" : "before"].map(([option, available]) => line(available ? "ok" : "ng", t(`opt_${option}`) + (available ? "" : ` ${t(`not_${rule.rule === "MON-CRIT-01" ? "criteria" : option}`)}`), t(available ? "can" : "cannot")))),
      el("p", "", t("mon_people")));
  });

  $$("[data-copy]").forEach((button) => {
    button.hidden = !navigator.clipboard;
    button.addEventListener("click", async () => {
      await navigator.clipboard.writeText($(button.dataset.copy).textContent);
      button.textContent = t("copied");
    });
  });

  /* Current section in the table of contents. */
  const links = new Map($$(".toc li a").map((a) => [a.getAttribute("href").slice(1), a]));
  const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    links.forEach((a) => a.removeAttribute("aria-current"));
    links.get(entry.target.id).setAttribute("aria-current", "true");
  }), { rootMargin: "-20% 0px -70% 0px" });
  links.forEach((_, id) => observer.observe(document.getElementById(id)));
})();
