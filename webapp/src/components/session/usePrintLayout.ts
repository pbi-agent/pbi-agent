import { useEffect } from "react";

/** Prints on white whatever the theme, under the title of the session. `print.css` does the rest. */
export function usePrintLayout(title: string) {
  useEffect(() => {
    let restore: (() => void) | undefined;
    function prepare() {
      if (restore) return;
      const root = document.documentElement;
      const { theme } = root.dataset;
      const dark = root.classList.contains("dark");
      const pageTitle = document.title;
      root.dataset.theme = "light";
      root.classList.remove("dark");
      document.title = title;
      restore = () => {
        root.dataset.theme = theme;
        root.classList.toggle("dark", dark);
        document.title = pageTitle;
        restore = undefined;
      };
    }
    const finish = () => restore?.();
    window.addEventListener("beforeprint", prepare);
    window.addEventListener("afterprint", finish);
    return () => {
      window.removeEventListener("beforeprint", prepare);
      window.removeEventListener("afterprint", finish);
      finish();
    };
  }, [title]);
}
