import { api, dates, el, nameOf, picture, plainYear, searchUrl, webUrl } from "/static/common.js";

const MUSEUMS = { met: "The Metropolitan Museum of Art", cleveland: "The Cleveland Museum of Art" };
const article = document.querySelector("[data-artifact]");
const plate = document.querySelector("[data-plate]");
const text = document.querySelector("[data-text]");
const id = decodeURIComponent(location.pathname.split("/").pop());

// Return to the same results, not to an empty search.
const back = document.querySelector("[data-back]");
const previous = document.referrer && new URL(document.referrer);
if (previous && previous.origin === location.origin && previous.pathname === "/search" && previous.search) {
  back.href = previous.pathname + previous.search;
  back.textContent = "Back to results";
}

const link = (value) =>
  value && value.length <= 200 ? el("a", { href: searchUrl(value) }, value) : value;

function draw(item) {
  const name = nameOf(item);
  document.title = `${name} | ArchaeoSearch`;
  const museum = MUSEUMS[item.source.name] ?? item.source.name;
  const page = webUrl(item.source.url);
  const full = item.image && webUrl(item.image.url);

  plate.replaceChildren(
    picture(item, name),
    el(
      "figcaption",
      {},
      full
        ? el("a", { href: full, target: "_blank", rel: "noopener" }, "Open the full picture")
        : "We have no picture for this record yet. The museum's page may have one.",
    ),
  );

  const facts = [
    ["Type", link(item.artifact_type)],
    ["Culture", link(item.civilization)],
    ["Period", link(item.period)],
    ["Date", dates(item.date_start, item.date_end)],
    ["Material", link(item.material)],
    ["Dimensions", item.dimensions],
  ];
  text.replaceChildren(
    el("h1", {}, name),
    item.description ? el("p", { class: "lead" }, item.description) : "",
    timeline(item.date_start, item.date_end),
    el(
      "dl",
      { class: "facts-table" },
      facts.map(([label, value]) =>
        el("div", {}, el("dt", {}, label), el("dd", { class: value ? "" : "unknown" }, value ?? "Not recorded")),
      ),
    ),
    item.motifs.length
      ? el(
          "section",
          { class: "shown" },
          el("h2", {}, "Tagged by the museum"),
          el("p", { class: "chips" }, item.motifs.map((motif) => el("a", { class: "chip", href: searchUrl(motif) }, motif))),
        )
      : "",
    el(
      "section",
      { class: "origin" },
      el("h2", {}, "Source"),
      el("p", {}, `${museum}, object ${item.source.object_id}. Record licence: ${item.source.metadata_license}.`),
      el(
        "p",
        { class: "actions" },
        page && el("a", { class: "button", href: page, target: "_blank", rel: "noopener" }, "See it at the museum"),
        copyButton(`${name}. ${museum}, object ${item.source.object_id}. ${item.source.url}`),
      ),
    ),
  );
}

function copyButton(citation) {
  const button = el("button", { type: "button", class: "button quiet" }, "Copy citation");
  button.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(citation);
      button.textContent = "Citation copied";
    } catch {
      button.textContent = "Could not copy";
    }
    setTimeout(() => (button.textContent = "Copy citation"), 2000);
  });
  return button;
}

// Places the date range between 4000 BCE, or earlier if needed, and today.
function timeline(start, end) {
  if (start === null || end === null || start > end) return "";
  const now = new Date().getFullYear();
  const first = Math.min(-4000, Math.floor(start / 1000) * 1000);
  const position = (year) => (100 * (Math.min(year, now) - first)) / (now - first);
  const span = el("span", { class: "span" });
  span.style.left = `${position(start)}%`;
  span.style.width = `${position(end) - position(start)}%`;
  const zero = el("span", { class: "tick" }, "1 CE");
  zero.style.left = `${position(1)}%`;
  // On a very long scale the two labels would overlap.
  zero.hidden = position(1) > 85;
  return el(
    "div",
    { class: "timeline", ariaHidden: "true" },
    el("div", { class: "track" }, span),
    el("div", { class: "ticks" }, el("span", {}, `${plainYear(first)} BCE`), zero, el("span", {}, "Today")),
  );
}

function problem(title, message, retry) {
  document.title = `${title} | ArchaeoSearch`;
  article.classList.add("without-plate");
  text.replaceChildren(
    el("h1", {}, title),
    el("p", { class: "lead" }, message),
    retry
      ? el("button", { type: "button", class: "button", onclick: () => location.reload() }, "Try again")
      : el("a", { class: "button", href: "/search" }, "Search instead"),
  );
}

try {
  draw(await api(`artifacts/${encodeURIComponent(id)}`));
} catch (error) {
  if (error.status === 404 || error.status === 422) {
    problem("There is no record here", "The address may be mistyped, or the record may have been withdrawn.");
  } else {
    problem("This record did not load", "The server may be starting or busy.", true);
  }
}
article.removeAttribute("aria-busy");
