/**
 * Die Vorgaben an die Wörter eines erzeugten Texts, gemerkt je Sprecher.
 *
 * Eine Wortliste gilt über viele Texte und soll nicht jedes Mal neu getippt
 * werden. Je Sprecher, weil sich mehrere einen Browser teilen können und die
 * Übungswörter des einen für den anderen falsch wären.
 */
import type { Vorgaben } from './api';

const VORSILBE = 'wortlaut.vorgaben.';

const LEER: Vorgaben = {
  wortschatz: 'frei',
  uebungswoerter: [],
  silben_median: null,
  silben_max: null,
};

export function ladeVorgaben(sprecher: string): Vorgaben {
  try {
    return { ...LEER, ...JSON.parse(localStorage.getItem(VORSILBE + sprecher) ?? '{}') };
  } catch {
    return { ...LEER };
  }
}

export function merkeVorgaben(sprecher: string, vorgaben: Vorgaben): void {
  localStorage.setItem(VORSILBE + sprecher, JSON.stringify(vorgaben));
}
