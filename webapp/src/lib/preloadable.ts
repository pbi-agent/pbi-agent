import { lazy, type ComponentType, type LazyExoticComponent } from "react";

type Module<Props> = { default: ComponentType<Props> };

/** Answers at once, which `lazy` accepts as well: it takes anything with a `then`. */
function ready<Props>(module: Module<Props>): Promise<Module<Props>> {
  return { then: (resolve: (value: Module<Props>) => void) => resolve(module) } as Promise<Module<Props>>;
}

/**
 * A `lazy` component whose code can be fetched ahead of time. It then renders
 * right away the first time, while `lazy` alone would show the fallback, and
 * React keeps a fallback for 300 ms once it is on screen.
 */
export function preloadable<Props>(load: () => Promise<ComponentType<Props>>): LazyExoticComponent<ComponentType<Props>> & {
  preload: () => Promise<void>;
} {
  let loaded: Module<Props> | null = null;
  const fetchModule = async () => {
    loaded = { default: await load() };
    return loaded;
  };
  return Object.assign(lazy(() => (loaded ? ready(loaded) : fetchModule())), {
    preload: async () => {
      if (!loaded) await fetchModule();
    },
  });
}
