// Shared by every page. Museum text is only ever added as text, never as HTML.

export function el(tag, properties = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(properties)) {
    if (value === null || value === undefined || value === false) continue;
    if (name === "class") node.className = value;
    else if (name in node) node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.flat().filter((child) => child !== null && child !== undefined));
  return node;
}

export class ApiError extends Error {
  constructor(status) {
    super(`API answered ${status}`);
    this.status = status;
  }
}

export async function api(path, parameters = {}, signal) {
  const response = await fetch(`/api/v1/${path}?${new URLSearchParams(parameters)}`, { signal });
  if (!response.ok) throw new ApiError(response.status);
  return response.json();
}

export const number = (value) => new Intl.NumberFormat("en").format(value);
export const searchUrl = (q) => `/search?${new URLSearchParams({ q })}`;

export function webUrl(value) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

// Years have no thousands separator until they reach five digits.
export const plainYear = (year) => {
  const value = Math.abs(year);
  return value < 10_000 ? String(value) : number(value);
};

// -2600 and -1900 become "2600 to 1900 BCE".
export function dates(start, end) {
  if (start === null && end === null) return null;
  const era = (year) => (year < 0 ? "BCE" : "CE");
  const show = (year) => `${plainYear(year)} ${era(year)}`;
  if (start === null) return `Until ${show(end)}`;
  if (end === null) return `From ${show(start)}`;
  if (start === end) return show(start);
  if (era(start) === era(end)) return `${plainYear(start)} to ${show(end)}`;
  return `${show(start)} to ${show(end)}`;
}

export const nameOf = (item) => item.title ?? item.artifact_type ?? "Untitled record";

// Museum pictures can be many megabytes. The Met keeps a smaller copy of each one.
// If it is missing, use the full picture, and if that fails too, show the pattern.
export function picture(item, alt) {
  const full = item.image && webUrl(item.image.url);
  if (!full) return pattern();
  const image = el("img", { alt, decoding: "async", src: full.replace("/original/", "/web-large/") });
  image.addEventListener("load", () => image.classList.add("loaded"));
  image.addEventListener("error", () => {
    if (image.src !== full) image.src = full;
    else image.replaceWith(pattern());
  });
  return image;
}

// Stands in for a picture we do not have. It is a repeat of intersecting circles, a
// design known from Indus pottery, and never pretends to show the object.
export function pattern() {
  const svg = circles(3, 40);
  svg.classList.add("pattern");
  return svg;
}

export function circles(count, size) {
  const SVG = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(SVG, "svg");
  const width = count * size;
  svg.setAttribute("viewBox", `0 0 ${width} ${width}`);
  svg.setAttribute("aria-hidden", "true");
  // Circles sit on a grid and on its midpoints, so every one crosses four others.
  for (let row = 0; row <= count * 2; row += 1) {
    for (let column = row % 2; column <= count * 2; column += 2) {
      const circle = document.createElementNS(SVG, "circle");
      circle.setAttribute("cx", (column * size) / 2);
      circle.setAttribute("cy", (row * size) / 2);
      circle.setAttribute("r", size / 2);
      circle.setAttribute("pathLength", 1);
      svg.append(circle);
    }
  }
  return svg;
}

export const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;

// Fade sections in as they are reached. Without this script they are simply visible.
export function reveal() {
  const sections = document.querySelectorAll("[data-reveal]");
  if (calm || !("IntersectionObserver" in window)) return;
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("revealed");
        observer.unobserve(entry.target);
      }
    },
    { rootMargin: "0px 0px -12% 0px" },
  );
  for (const section of sections) {
    section.classList.add("will-reveal");
    observer.observe(section);
  }
}

const page = document.body.dataset.page;
document.querySelector(`[data-nav="${page}"]`)?.setAttribute("aria-current", "page");

addEventListener("keydown", (event) => {
  const typing = event.target.closest?.("input, textarea, [contenteditable]");
  const box = document.querySelector("#q");
  if (event.key !== "/" || typing || !box || event.metaKey || event.ctrlKey) return;
  event.preventDefault();
  box.focus();
  box.select();
});
