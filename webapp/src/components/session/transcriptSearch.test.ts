import { findInTranscript } from "./transcriptSearch";

function transcript(html: string): HTMLElement {
  const root = document.createElement("div");
  root.innerHTML = html;
  return root;
}

const texts = (root: HTMLElement, query: string) => findInTranscript(root, query).map(String);

it("finds text in any case, also where formatting splits it", () => {
  const root = transcript("<div data-timeline-content><p>Compare <b>host</b>ing. Hosting costs</p></div>");
  expect(texts(root, "hosting")).toEqual(["hosting", "Hosting"]);
  expect(texts(root, "compare  HOSTING")).toEqual(["Compare hosting"]);
});

it("keeps to the messages, and to one paragraph at a time", () => {
  const root = transcript("<p>alpha</p><div data-timeline-content><p>alpha</p><p>beta</p><ul><li>beta</li></ul></div>");
  expect(texts(root, "alpha")).toHaveLength(1);
  expect(texts(root, "alphabeta")).toEqual([]);
  expect(texts(root, "alpha beta")).toEqual([]);
  expect(texts(root, "beta")).toHaveLength(2);
});

it("takes special characters as they are, and nothing for no query", () => {
  const root = transcript("<div data-timeline-content><p>cost (a+b)* is $5.00, not 5x00</p></div>");
  expect(texts(root, "(a+b)*")).toEqual(["(a+b)*"]);
  expect(texts(root, "5.00")).toEqual(["5.00"]);
  expect(texts(root, "  ")).toEqual([]);
});
