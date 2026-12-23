import { expect, it } from "vitest";
import { mendPreview } from "./markdownPreview";

it.each([
  ["prose after a closed fence", "```sh\nls\n```\n\nSee **results", "```sh\nls\n```\n\nSee **results**"],
  ["prose right below a closed fence", "```sh\nls\n```\nSee **results", "```sh\nls\n```\nSee **results**"],
  ["prose right below a fence with blank lines", "```sh\n# test\n\necho \"20~25\"\n```\nSee **results",
    "```sh\n# test\n\necho \"20~25\"\n```\nSee **results**"],
  ["a nested list item", "- a\n    - See **results", "- a\n    - See **results**"],
  ["prose after a fence in a list", "- Run:\n\n  ```sh\n  ls\n  ```\n\n  See **results", "- Run:\n\n  ```sh\n  ls\n  ```\n\n  See **results**"],
  ["an unfinished formula", "Then\n\n$$\nE = mc^2", "Then\n\n$$\nE = mc^2\n$$"],
])("mends %s", (_name, source, expected) => {
  expect(mendPreview(source)).toBe(expected);
});

it.each([
  ["an open fence", "```py\nfoo(**kw"],
  ["an open fence with blank lines", "```py\nx = 1\n\nfoo(**kw"],
  ["an open fence in a list", "- ```py\n  x = 1\n\n  foo(**kw"],
  ["an open fence in a deeper list", "1. a\n   - b\n\n     ```py\n     x = 1\n\n     foo(**kw"],
  ["code in a deeper list fence", "1. a\n    ```sh\n    echo \"20~25\"\n    ```\n    done"],
  ["indented code after a closed fence", "```sh\nls\n```\n\n    foo(**kw"],
  ["a literal fence marker", "Use ``` to open and **bold"],
])("leaves %s alone", (_name, source) => {
  expect(mendPreview(source)).toBe(source);
});
