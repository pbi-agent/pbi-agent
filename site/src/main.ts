import { lightMark } from "./metal";

const lid = document.querySelector<HTMLElement>(".lid");
const canvas = lid?.querySelector("canvas");
const mark = lid?.querySelector<SVGElement>(".lid__mark");
if (lid && canvas && mark) lightMark(lid, canvas, mark);

// A hundred lines, of which forty stay once the scale is in view.
const lines = document.querySelector<HTMLElement>(".less__lines");
if (lines) {
  for (let n = 0; n < 100; n++) {
    const line = document.createElement("i");
    line.style.setProperty("--n", String(n));
    lines.append(line);
  }
  const scale = lines.parentElement;
  const observer = new IntersectionObserver(
    ([entry]) => {
      if (!entry?.isIntersecting) return;
      scale?.classList.add("is-reduced");
      observer.disconnect();
    },
    { threshold: 0.6 },
  );
  observer.observe(lines);
}

const status = document.querySelector<HTMLElement>(".status");
for (const button of document.querySelectorAll<HTMLButtonElement>("[data-copy]")) {
  let reset = 0;
  button.hidden = false;
  button.addEventListener("click", () => {
    navigator.clipboard.writeText(button.dataset.copy ?? "").then(
      () => say("Copied"),
      () => say("Press ⌘C or Ctrl+C"),
    );
    const say = (text: string) => {
      button.textContent = text;
      if (status) status.textContent = text;
      clearTimeout(reset);
      reset = window.setTimeout(() => {
        button.textContent = "Copy";
        if (status) status.textContent = "";
      }, 2000);
    };
  });
}
