/**
 * Wie die Zahlen aus der Auswertung der Trainingsgeschichte zu lesen sind -
 * einmal für Equalizer, Rangfolge und Batch.
 */
import type { Abstand, Bestellung, Strategie } from './api';

/** `-0.118` → `−12 %`, mit Vorzeichen: Gemeint ist immer ein Abstand. */
export function prozentText(anteil: number): string {
  const prozent = Math.round(anteil * 100);
  const vorzeichen = prozent > 0 ? '+' : prozent < 0 ? '−' : '±';
  return `${vorzeichen}${Math.abs(prozent)}\u00a0%`;
}

export const bereichText = (abstand: Abstand): string =>
  `zu 95\u00a0% zwischen ${prozentText(abstand.unten)} und ${prozentText(abstand.oben)}`;

/** Ob der Bereich die Null ausschließt, und wenn ja, in welche Richtung - weniger Fehler ist besser. */
export function richtung(abstand: Abstand): 'besser' | 'schlechter' | 'offen' {
  if (abstand.oben < 0) return 'besser';
  return abstand.unten > 0 ? 'schlechter' : 'offen';
}

/**
 * Was ein Batch nacheinander rechnet - dieselbe Regel wie
 * `services/strategien.reihenfolge`, hier nur zum Ansehen vor dem Bestellen.
 */
export function reihenfolge<T>(beste: T, folge: T[], besteMal: number, folgeMal: number): T[] {
  return [
    ...Array.from({ length: folgeMal }, () => [beste, ...folge]).flat(),
    ...Array.from({ length: besteMal - folgeMal }, () => beste),
  ];
}

/** Nur, was eine Bestellung ausmacht - ohne die Zahlen daneben. */
export function alsBestellung(strategie: Strategie): Bestellung {
  return {
    methode: strategie.methode,
    grundmodell: strategie.grundmodell,
    lora_ziele: strategie.lora_ziele,
    lora_rang: strategie.lora_rang,
    auswahl: strategie.auswahl,
    korrekturgewicht: strategie.korrekturgewicht,
    selbsttraining: strategie.selbsttraining,
    abschluss: strategie.abschluss,
    augmentierung: strategie.augmentierung,
    dauer: strategie.dauer,
    steuerung: strategie.steuerung,
    fenster: strategie.fenster,
    tempowahl: strategie.tempowahl,
    kontext: strategie.kontext,
  };
}
