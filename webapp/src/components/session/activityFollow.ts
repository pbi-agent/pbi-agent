import { createContext } from "react";

export const ActivityFollow = createContext({
  paused: false,
  pause: () => {},
  resume: () => {},
  jump: 0,
});
