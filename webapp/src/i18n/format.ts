import { i18n, msg } from "./index";
import type englishUI from "./en-ui.json";

/** Resolve at the point of use: System and explicit preferences can change live. */
export function locale() {
  return i18n.language === "fr" ? "fr-FR" : "en-US";
}

const compactFormats = {
  "en-US": new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }),
  "fr-FR": new Intl.NumberFormat("fr-FR", { notation: "compact", maximumFractionDigits: 1 }),
};

export function compactNumber(value: number) {
  return compactFormats[locale()].format(value);
}

export function decimal(value: number, digits: number) {
  return value.toLocaleString(locale(), { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function usd(value: number, digits: number) {
  const amount = decimal(value, digits);
  return locale() === "fr-FR" ? `${amount}\u00a0$US` : `$${amount}`;
}

type CountKey = keyof typeof englishUI.counts extends infer Key
  ? Key extends `${infer Base}_one` ? Base : never
  : never;

export function countLabel(count: number, key: CountKey) {
  return msg(`counts.${key}`, { count, amount: count.toLocaleString(locale()) });
}
