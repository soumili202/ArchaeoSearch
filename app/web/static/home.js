import { api, calm, circles, el, number, reveal, searchUrl } from "/static/common.js";

const STARTS = [
  ["unicorn indus", "The seals that started this project"],
  ["cylinder seal", "Rolled across clay to sign and secure"],
  ["amulet faience", "Small protective objects, often Egyptian"],
  ["lapis lazuli", "Blue stone traded across Asia"],
  ["terracotta", "Fired clay, from figurines to lamps"],
  ["cuneiform", "Writing pressed into clay"],
];

const seal = document.querySelector("[data-seal]");
for (const [index, circle] of [...circles(4, 100).children].entries()) {
  circle.style.setProperty("--order", index);
  seal.append(circle);
}

// The seal presses down when a search is sent.
document.querySelector("form.search").addEventListener("submit", (event) => {
  const form = event.currentTarget;
  if (calm || form.dataset.sent) return;
  event.preventDefault();
  form.dataset.sent = "yes";
  seal.classList.add("pressed");
  setTimeout(() => form.submit(), 260);
});
// The browser can restore this page from memory with the seal still pressed.
addEventListener("pageshow", () => {
  delete document.querySelector("form.search").dataset.sent;
  seal.classList.remove("pressed");
});

const list = document.querySelector("[data-starts]");
for (const [q, note] of STARTS) {
  const count = el("span", { class: "start-count" });
  list.append(
    el(
      "li",
      {},
      el("a", { href: searchUrl(q) }, el("strong", {}, q), el("span", {}, note), count),
    ),
  );
  api("artifacts", { q, limit: 1 })
    .then((page) => {
      count.textContent = `${number(page.total)} ${page.total === 1 ? "record" : "records"}`;
      count.classList.add("ready");
    })
    .catch(() => {});
}

const show = (name, value) => {
  const figure = document.querySelector(`[data-figure="${name}"]`);
  figure.textContent = value;
  figure.classList.add("ready");
};

api("collection")
  .then((collection) => {
    show("artifacts", number(collection.artifacts));
    show("with_images", number(collection.with_images));
    const checked = collection.last_checked && new Date(collection.last_checked);
    show(
      "last_checked",
      checked
        ? checked.toLocaleDateString("en", { day: "numeric", month: "short", year: "numeric" })
        : "Not yet",
    );
  })
  .catch(() => {
    document.querySelector("[data-figures]").hidden = true;
  });

reveal();
