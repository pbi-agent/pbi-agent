/**
 * Applies a change and lets the browser glide `element` from its old place and
 * size to the new one. Without support, or with reduced motion, it just happens.
 */
export function morph(element: HTMLElement | null, update: () => void): void {
  if (
    !element
    || document.hidden
    || typeof document.startViewTransition !== "function"
    || window.matchMedia("(prefers-reduced-motion: reduce)").matches
  ) {
    update();
    return;
  }
  const root = document.documentElement;
  element.style.viewTransitionName = "morph";
  root.dataset.morphing = "";
  const { ready, finished } = document.startViewTransition(update);
  // The browser may skip the animation, never the change.
  ready.catch(() => {});
  const done = () => {
    element.style.viewTransitionName = "";
    delete root.dataset.morphing;
  };
  finished.then(done, done);
}
