/**
 * Die Trennmuster holen, sobald sie jemand braucht.
 *
 * Sie wiegen gepackt rund 140 KB und stehen deshalb nicht im Bündel der App,
 * sondern in einem eigenen Stück. Wer die Silben ausgeschaltet hat oder ein
 * anderssprachiges Profil benutzt, lädt sie nie.
 */
import { baueZerleger, type Zerleger } from './silben';

/** `null`, solange nichts geladen ist - dann steht der Text einfarbig da. */
export const silben = $state<{ zerleger: Zerleger | null }>({ zerleger: null });

let laeuft: Promise<void> | null = null;

export function ladeSilben(): Promise<void> {
  laeuft ??= hole().catch((ursache) => {
    // Ohne Muster bleibt der Text einfarbig und lesbar. Die nächste Ansicht
    // versucht es noch einmal.
    console.warn('Trennmuster nicht geladen', ursache);
    laeuft = null;
  });
  return laeuft;
}

async function hole(): Promise<void> {
  const [{ hyphenateSync }, { default: ausnahmen }] = await Promise.all([
    import('hyphen/de-1996'),
    import('./silben-ausnahmen.txt?raw'),
  ]);
  const muster: Zerleger = (wort) =>
    hyphenateSync(wort, { hyphenChar: '|', minWordLength: 2 }).split('|');
  silben.zerleger = baueZerleger(muster, ausnahmen);
}
