import { api, dates, el, nameOf, number, picture, searchUrl } from "/static/common.js";

const PAGE_SIZE = 20;
const LAST_OFFSET = 1_000_000;

const form = document.querySelector("form.search");
const box = document.querySelector("#q");
const count = document.querySelector("[data-count]");
const results = document.querySelector("[data-results]");
const pager = document.querySelector("[data-pager]");
let request = null;

function address() {
  const parameters = new URLSearchParams(location.search);
  const page = Number.parseInt(parameters.get("page") ?? "1", 10);
  return { q: (parameters.get("q") ?? "").trim(), page: page > 0 ? page : 1 };
}

function urlFor(q, page) {
  return page > 1 ? `${searchUrl(q)}&page=${page}` : searchUrl(q);
}

async function show() {
  const { q, page } = address();
  request?.abort();
  request = new AbortController();
  const { signal } = request;

  box.value = q;
  pager.hidden = true;
  document.title = q ? `${q} | ArchaeoSearch` : "Search | ArchaeoSearch";
  if (!q) {
    count.textContent = "";
    results.replaceChildren();
    message("What are you looking for?", "Type an object, a motif, a material or a culture.");
    box.focus();
    return;
  }

  count.textContent = "Searching…";
  results.setAttribute("aria-busy", "true");
  results.replaceChildren(...Array.from({ length: 5 }, bones));

  const offset = Math.min((page - 1) * PAGE_SIZE, LAST_OFFSET);
  try {
    const found = await api("artifacts", { q, limit: PAGE_SIZE, offset }, signal);
    draw(q, page, found);
  } catch (error) {
    if (signal.aborted) return;
    count.textContent = "";
    results.replaceChildren();
    if (error.status === 422) {
      message("That search is too long.", "Use up to 200 characters.");
    } else {
      message("The search did not go through.", "The server may be starting or busy.", () => show());
    }
  } finally {
    if (!signal.aborted) results.removeAttribute("aria-busy");
  }
}

function draw(q, page, found) {
  const words = q.split(/\s+/);
  count.textContent = `${number(found.total)} ${found.total === 1 ? "record" : "records"}`;
  results.replaceChildren(...found.items.map((item, index) => row(item, index, words)));

  if (found.total === 0) {
    message(
      "No record has all of these words.",
      words.length > 1 ? "Try one of them on its own:" : "Check the spelling, or try a broader word.",
      null,
      words.length > 1 ? words.slice(0, 6) : [],
    );
  } else if (found.items.length === 0) {
    message("There are no results this far along.", "Go back to the first page.", () => go(q, 1));
  }
  drawPager(q, page, found.total);
}

function row(item, index, words) {
  const frame = el("div", { class: "thumb" }, picture(item, ""));
  // A tag can be the only reason for a match, so show the tags that matched.
  const tags = item.motifs.filter((motif) =>
    words.some((word) => motif.toLowerCase().includes(word.toLowerCase())),
  );
  const facts = [item.civilization, item.period, dates(item.date_start, item.date_end)];
  const link = el(
    "a",
    { href: `/artifacts/${item.id}` },
    frame,
    el(
      "div",
      { class: "result-text" },
      el("h2", {}, highlight(nameOf(item), words)),
      el("p", { class: "facts" }, facts.filter(Boolean).join(", ")),
      item.material && el("p", { class: "material" }, highlight(item.material, words)),
      tags.length ? el("p", { class: "material" }, "Tagged ", highlight(tags.join(", "), words)) : null,
    ),
  );
  // The picture frame grows into the one on the next page.
  link.addEventListener("click", () => {
    frame.style.viewTransitionName = "plate";
  });
  const entry = el("li", {}, link);
  entry.style.setProperty("--order", Math.min(index, 10));
  return entry;
}

function highlight(text, words) {
  const wanted = words.filter(Boolean).map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!wanted.length) return [text];
  // A capturing group keeps the matches, at every odd position.
  return text
    .split(new RegExp(`(${wanted.join("|")})`, "gi"))
    .map((part, index) => (index % 2 ? el("mark", {}, part) : part));
}

function bones() {
  return el(
    "li",
    { class: "waiting", ariaHidden: "true" },
    el("div", { class: "thumb bone" }),
    el("div", { class: "result-text" }, el("div", { class: "bone bone-title" }), el("div", { class: "bone bone-short" })),
  );
}

function message(title, text, retry, words = []) {
  results.replaceChildren(
    el(
      "li",
      { class: "message" },
      el("h2", {}, title),
      el("p", {}, text),
      words.length
        ? el("p", { class: "chips" }, words.map((word) => el("a", { class: "chip", href: searchUrl(word) }, word)))
        : null,
      retry ? el("button", { type: "button", class: "button", onclick: retry }, "Try again") : null,
    ),
  );
}

function drawPager(q, page, total) {
  const pages = Math.min(Math.ceil(total / PAGE_SIZE), LAST_OFFSET / PAGE_SIZE + 1);
  pager.hidden = pages < 2 || page > pages;
  if (pager.hidden) return;
  const step = (label, target, enabled) =>
    enabled
      ? el("a", { class: "button", href: urlFor(q, target), "data-page-link": target }, label)
      : el("span", { class: "button off", ariaHidden: "true" }, label);
  pager.replaceChildren(
    step("Previous", page - 1, page > 1),
    el("span", {}, `Page ${number(page)} of ${number(pages)}`),
    step("Next", page + 1, page < pages),
  );
}

function go(q, page) {
  history.pushState(null, "", urlFor(q, page));
  scrollTo({ top: 0 });
  show();
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const q = box.value.trim();
  if (q) go(q, 1);
});
pager.addEventListener("click", (event) => {
  const link = event.target.closest("[data-page-link]");
  if (!link || event.metaKey || event.ctrlKey || event.shiftKey) return;
  event.preventDefault();
  go(address().q, Number(link.dataset.pageLink));
});
addEventListener("popstate", show);
// Coming back from an artefact can restore a frame that still has its name.
addEventListener("pageshow", () => {
  for (const frame of document.querySelectorAll(".thumb")) frame.style.viewTransitionName = "";
});

show();
