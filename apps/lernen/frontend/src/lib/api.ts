/**
 * Der einzige Ort, an dem diese App mit ihrem Backend spricht.
 *
 * Jede Anfrage trägt den Zugang des Sprechers - denselben, den „hören" für ihn
 * ausgegeben hat und der in demselben Browser liegt (siehe `$ui/zugang`). Den
 * Sprecher nennt trotzdem keine Anfrage: Der Server leitet ihn aus dem Zugang
 * ab (`backend/deps.py`). Ein Modell gehört zu genau einem Menschen, und wer
 * hier eines trainiert, trainiert sein eigenes.
 */

import { alsJson, api } from '$ui/api';
import { mitSchluessel } from '$ui/schluessel.svelte';
// Wer der Server in diesem Browser sieht - die Form steht in `$ui/wer`, weil
// alle drei Apps dieselbe Antwort lesen. Diese hier bekommt sie von „hören".
import type { Wer } from '$ui/wer';
import type { AufsichtAufnahme, Guteskala } from '$ui/aufnahme';
export { setzeZugang, zugang } from '$ui/zugang';

/**
 * Wie der Korpus auf die Faltungen der Kreuzvalidierung fällt.
 *
 * Ohne Liste der Aufnahmen: Die steht unter „Meine Daten", einmal und
 * vollständig (siehe `lib/Aufteilung.svelte`).
 */
export type Aufteilung = {
  /** Wie viele Faltungen gerechnet werden - die Zahl kommt vom Server. */
  faltungen: number;
  aufnahmen: number;
  sekunden: number;
  /** Faltung (als Zeichenkette) → wie viele Aufnahmen darin liegen. */
  je_faltung: Record<string, number>;
  /** Ob jede Faltung wenigstens eine Aufnahme hat. */
  genug: boolean;
};

/**
 * Ein Grundmodell zur Wahl - und was es verträgt.
 *
 * `methoden` steht dabei, damit die Oberfläche die unmögliche Kombination gar
 * nicht erst anbietet: Volles Feintuning von `medium` sprengt den Speicher der
 * Karte (siehe `wortlaut/laeufe.py`).
 */
export type Grundmodell = {
  schluessel: string;
  name: string;
  erklaerung: string;
  methoden: string[];
  /** Die LoRA-Zusätze, die auf die Karte passen, als `ziele/rang`. */
  lora: string[];
  /** Sein Anfang im Optionscode: `S`, `M`, `L3`. */
  code: string;
};

/** Eine Wahlmöglichkeit beim Beauftragen - eine der Achsen eines Laufs. */
export type Wahl = {
  schluessel: string;
  name: string;
  erklaerung: string;
  /** Ihr Glied im Optionscode; leer bei der Vorgabe einer Achse. */
  code: string;
};

/** Der Modellstand, der aus einem Lauf hervorging - er ginge beim Löschen mit. */
export type StandHinweis = {
  version: string;
  freigegeben: boolean;
};

export type Lauf = {
  job_id: string;
  sprecher_id: string;
  /** Alle Achsen als Optionscode, etwa `ML-A-C` (`wortlaut/laeufe.optionscode`). */
  code: string;
  methode: string;
  /** Ob der Lauf auch auf Kopien mit Rauschen lernte (Code `A`). */
  rauschkopie: boolean;
  /** Nur bei LoRA: wo der Zusatz sitzt (qv | alle | encoder | decoder) und sein Rang. */
  lora_ziele: string;
  lora_rang: string;
  /** Worauf gelernt wurde: alle | kern (`wortlaut/laeufe.py`, „Die Auswahl"). */
  auswahl: string;
  /** Womit Korrekturen zählen: 0.5 | 0.25 | 0.75 | 1.0 | verlauf. */
  korrekturgewicht: string;
  /** Ob unbestätigte Diktate selbst beschriftet mitlernen: aus | an. */
  selbsttraining: string;
  /** Was am Ende mit den Gewichten geschah: bester | mittel | interpoliert | beides. */
  abschluss: string;
  /** Womit die Trainingsproben abgewandelt wurden: keine | masken | umgebung | voll. */
  augmentierung: string;
  /** Wie lange trainiert wurde: fest | geduldig. */
  dauer: string;
  /** Woran Checkpoint, Abbruch und α gewählt wurden: verlust | wer. */
  steuerung: string;
  /** Das Encoder-Fenster im Training: voll | gekuerzt. */
  fenster: string;
  /** Ob die Geschwindigkeit gesucht wurde oder die des Profils galt. */
  tempowahl: string;
  /** Womit jede Erkennung beginnt: aus | vokabular. */
  kontext: string;
  /**
   * Die Geschwindigkeit, mit der dieser Lauf wirklich gerechnet hat.
   * `null` heißt bei `optimal`: wird noch gesucht.
   */
  tempo: number | null;
  /** Ob der Faktor endgültig ist - bei `optimal` erst nach der letzten Faltung. */
  tempo_endgueltig: boolean;
  /** Das Whisper-Modell darunter - gegen das misst die Baseline. */
  basismodell: string;
  erstellt: string;
  /** wartet | laeuft | fertig | gescheitert | abgebrochen */
  status: string;
  stufe: string;
  /** Welche Faltung gerade rechnet (ab 0); null heißt: das Endmodell. */
  faltung: number | null;
  faltungen_gesamt: number;
  /** 0 bis 1; `null`, solange der Trainer die Schrittzahl nicht genannt hat. */
  anteil: number | null;
  aufnahmen: number;
  zeilen: Record<string, number>;
  /** Beim Kern: worauf gelernt wird - schon vor der Wahl. `null` heißt: auf allem. */
  /** Worauf gelernt wird; beim Kern vor der Wahl geschätzt. */
  trainingsproben: number;
  trainingsproben_geschaetzt: boolean;
  kern_aufnahmen: number | null;
  /** Wie viele Aufnahmen der Trainer vor der Wahl noch nachmisst. */
  kern_offen: number;
  version: string | null;
  /** Der kurze Code des Standes aus diesem Lauf (`K7M2Q`); null, solange keiner da ist. */
  kennung: string | null;
  fehler: string | null;
  /** `null`, solange kein Modell aus diesem Lauf entstanden ist. */
  stand: StandHinweis | null;
  /** Nicht, solange er rechnet; ein hängender schon. */
  loeschbar: boolean;
  /** Anhalten verlangt, der Trainer hat den Prozess aber noch nicht beendet. */
  wird_angehalten: boolean;
  /** Gescheitert oder angehalten - dann lässt er sich neu starten. */
  neu_startbar: boolean;
  /** Sagt `laeuft`, schreibt aber nichts mehr (`wortlaut/laeufe.py`). */
  haengt: boolean;
  /** Sekunden ohne Schreiben, nur bei `laeuft`. */
  stillstand_s: number | null;
  /** Der wievielte Lauf in welchem Batch; `null` bei einem einzeln bestellten. */
  batch: { kennung: string; stelle: number; von: number } | null;
};

export type Punkt = {
  schritt: number;
  epoche: number;
  verlust: number | null;
  lernrate: number | null;
  wer: number | null;
};

/**
 * Ein Vertrauensbereich um einen Mittelwert - gerechnet in
 * `wortlaut/streuung.py`, blockweise über die Aufnahmen.
 *
 * `mittel` ist **derselbe** Wert, der auch ohne Bereich in der Tabelle steht.
 * Der Bereich tritt daneben, nicht an seine Stelle.
 */
export type Intervall = {
  mittel: number;
  unten: number;
  oben: number;
  /** Der Standardfehler des Mittelwerts - die Streuung der Ziehungen. */
  streuung: number;
  /** Über wie viele Aufnahmen gezogen wurde. */
  bloecke: number;
  einheiten: number;
  /** Womit gerechnet wurde, z. B. `bootstrap/aufnahme/2000/0.95/20260913`. */
  marke: string;
};

/** Zwei Modelle auf denselben Aufnahmen, gepaart verglichen. */
export type Unterschied = {
  /** Dieses Modell minus das Vergleichsmodell. */
  differenz: number;
  unten: number;
  oben: number;
  /** Zweiseitiger Bootstrap-p-Wert zur Nullhypothese „kein Unterschied". */
  p: number;
  /** Ob der Bereich die Null ausschließt - nur dann ist etwas gezeigt. */
  belegt: boolean;
  bloecke: number;
  einheiten: number;
  marke: string;
};

export type Gegenueber = {
  mass: string;
  baseline: number | null;
  trainiert: number | null;
  besser: boolean | null;
  anzahl: number;
};

export type Laufliste = {
  laeufe: Lauf[];
  methoden: Wahl[];
  lora_ziele: Wahl[];
  lora_raenge: Wahl[];
  auswahlen: Wahl[];
  korrekturgewichte: Wahl[];
  selbsttraininge: Wahl[];
  abschluesse: Wahl[];
  augmentierungen: Wahl[];
  dauern: Wahl[];
  steuerungen: Wahl[];
  fenster: Wahl[];
  tempi: Wahl[];
  kontexte: Wahl[];
  grundmodelle: Grundmodell[];
  /** Die Vorgabe, worauf trainiert wird. */
  basismodell: string;
  /** Wie viele Faltungen ein Lauf rechnet. */
  faltungen: number;
  bereit: boolean;
  hinweis: string;
  /** Wie viele brauchbare Aufnahmen es gibt. */
  aufnahmen_jetzt: number;
  /** Wie viele davon der jüngste fertige Lauf noch nicht kannte. */
  aufnahmen_neu: number;
};

/** Ein Feld des Steckbriefs - Begriff, Wert und, wo nötig, die Einordnung. */
export type SteckbriefZeile = {
  begriff: string;
  wert: string;
  /** Was den Wert einordnet: Einheit, Herkunft, Vorbehalt. Leer, wo er für sich steht. */
  hinweis: string;
  /** `zeit` heißt: `wert` ist ein ISO-Zeitstempel und wird hier formatiert. */
  art: string;
};

export type Laufeinzeln = {
  lauf: Lauf;
  /** Jede Achse benannt, auch die auf Vorgabe - vom Server beschriftet. */
  steckbrief: SteckbriefZeile[];
  kurve_training: Punkt[];
  kurve_validierung: Punkt[];
  /** Je Maß Baseline und trainiert. */
  vergleich: Gegenueber[];
  protokoll: string;
};

/** Ein Maß in der Modelltabelle, beschriftet vom Server. */
export type Mass = {
  schluessel: string;
  name: string;
  kurz: string;
  erklaerung: string;
  /** Ob ein hoher Wert der bessere ist - die Fehlerraten sind andersherum. */
  hoch_ist_gut: boolean;
  einheit: string;
  stellen: number;
};

/** Eine Zeile der Modelltabelle: ein Grundmodell oder ein trainierter Stand. */
export type Modell = {
  ref: string;
  /** grundmodell | trainiert */
  art: string;
  name: string;
  herkunft: string;
  basismodell: string;
  methode: string | null;
  erstellt: string | null;
  version: string | null;
  /** Der kurze Code dieses Standes (`K7M2Q`); null bei einem Grundmodell. */
  kennung: string | null;
  /** Ein Satz, wenn mit diesem Stand etwas nicht stimmt - sonst leer. */
  vorbehalt: string;
  /** „nur 5 von 6 Faltungen", wenn das Endmodell nicht alle mittelt - sonst leer. */
  faltungen_hinweis: string;
  job_id: string | null;
  freigegeben: boolean;
  /** Worauf gemessen wurde: `cuda/int8_float16`, `cpu/int8`, leer = unbekannt oder gemischt. */
  rechenwerk: string;
  /** Maß → Wert. Leer heißt: auf den gemeinsamen Testaufnahmen nichts. */
  werte: Record<string, number>;
  /** Wie viele Aufnahmen in diesen Mitteln stecken. */
  aufnahmen: number;
  /** Maß → Vertrauensbereich. Leer, solange keiner angefordert wurde. */
  intervalle: Record<string, Intervall>;
  /** Maß → der gepaarte Abstand zum gewählten Vergleichsmodell. */
  unterschied: Record<string, Unterschied>;
};

export type Modelluebersicht = {
  modelle: Modell[];
  masse: Mass[];
  freigegeben: string;
  messaufnahmen: number;
  gemeinsame_aufnahmen: number;
  /** `false` heißt: Die Zahlen stehen nicht auf demselben Boden. */
  vergleichbar: boolean;
  /** `false` heißt: Die Rechenzeiten stammen von verschiedenen Maschinen. */
  zeit_vergleichbar: boolean;
  hinweis: string;
  /** Ob Bereiche gerechnet wurden: `aus` oder `aufnahme`. */
  intervall: string;
  /** Gegen welches Modell gepaart verglichen wurde; leer heißt: gegen keines. */
  vergleich_mit: string;
  streuung_marke: string;
};

/**
 * Ein Grundmodell im Einzelnen (`api/modelle.grundmodell`).
 *
 * Zwei Steckbriefe: was das Modell ist (aus der Modellkarte von OpenAI) und
 * was davon hier liegt und läuft (aus dem Modellcache gelesen). Darunter die
 * Zeile aus der Modelltabelle - und die des freigegebenen Modells, wenn das
 * ein anderes ist.
 */
export type Grundmodelleinzeln = {
  name: string;
  titel: string;
  erklaerung: string;
  freigegeben: boolean;
  /** Leer bei einem Grundmodell ohne Modellkarte. */
  steckbrief: SteckbriefZeile[];
  vor_ort: SteckbriefZeile[];
  modell: Modell | null;
  freigabe: Modell | null;
  masse: Mass[];
  vergleichbar: boolean;
};

/**
 * Was „schreiben" gerade lädt.
 *
 * Die Auskunft kommt aus der API von „schreiben" und nicht aus dieser App: Dort
 * wird diktiert, und eine zweite Wahrheit darüber wäre eine zu viel. Dass die
 * Modellübersicht sie trotzdem zeigt, hat denselben Grund wie alles andere auf
 * dieser Seite - hier steht die eine Antwort auf „womit spreche ich?".
 */
export type Diktatmodell = {
  sprecher_id: string;
  ref: string;
  basismodell: string;
  trainiert: boolean;
  beschriftung: string;
};

/**
 * Alle Wege dieser App liegen unter ihrem Pfad, die API eingeschlossen.
 * `BASE_URL` ist das `base` aus der Vite-Konfiguration (`/lernen/`) - so steht
 * der Ort an einer Stelle und nicht zweimal. Wie eine Anfrage hinausgeht und
 * wie ein Fehlschlag aussieht, steht in `$ui/api` - einmal für alle drei Apps.
 */
const { anfrage } = api(`${import.meta.env.BASE_URL}api`);

export const aufteilung = () => anfrage<Aufteilung>('/aufteilung');

export const laeufe = () => anfrage<Laufliste>('/laeufe');

/** Ein Lauf im Einzelnen: Steckbrief, Kurven, Vergleich mit der Baseline. */
export const lauf = (jobId: string) => anfrage<Laufeinzeln>(`/laeufe/${jobId}`);

/**
 * Einen Lauf beauftragen - mit Trainerschlüssel im eigenen Kopf; in
 * `Authorization` liegt der Zugang, der sagt, wessen Modell entsteht.
 */
export type Bestellung = {
  methode: string;
  lora_ziele: string;
  lora_rang: string;
  auswahl: string;
  korrekturgewicht: string;
  selbsttraining: string;
  abschluss: string;
  augmentierung: string;
  dauer: string;
  steuerung: string;
  fenster: string;
  tempowahl: string;
  kontext: string;
  grundmodell: string;
};

/**
 * Die Achsen als Objekt: gleich typisierte Argumente ließen sich unbemerkt
 * vertauschen. Der Schlüssel ist Erlaubnis, nicht Bestellung - er kommt aus
 * den Zugangsdaten (`$ui/schluessel.svelte`).
 */
export const beauftrage = (bestellung: Bestellung) =>
  anfrage<Lauf>('/laeufe', {
    ...alsJson(bestellung),
    headers: mitSchluessel(['trainer'], { 'Content-Type': 'application/json' }),
  });

/** Ein relativer Abstand der WER mit 95-%-Bereich: `-0.1` heißt ein Zehntel weniger Fehler. */
export type Abstand = { wert: number; unten: number; oben: number };

/** Eine Strategie aus der Trainingsgeschichte oder ein Vorschlag - sie trägt ihre Bestellung. */
export type Strategie = Bestellung & {
  code: string;
  /** Wie oft gerechnet; null bei einem Vorschlag. */
  laeufe: number;
  /** Wie viele Faltungen dabei abstürzten. */
  abstuerze: number;
  /** Gegen die beste. */
  abstand: Abstand;
  deutlich_schlechter: boolean;
  /** Die erwartete WER auf den verglichenen Aufnahmen; `null`, solange nichts gerechnet ist, und im Gesamtwissen. */
  wer: number | null;
  dauer_s: number | null;
  /** Warum sie sich nicht bestellen lässt; leer, wenn doch. */
  gesperrt: string;
};

/** Was eine Option gegenüber der Vorgabe ihrer Achse ausmacht. */
export type Wirkung = {
  feld: string;
  wert: string;
  laeufe: number;
  vorgabe: boolean;
  /** `null`, solange kein Lauf mit ihr einem ohne sie gegenübersteht. */
  abstand: Abstand | null;
};

/** Was die Läufe dieses Sprechers - oder alle - über die Strategien sagen (`services/strategien.py`). */
export type Befund = {
  /** Die beste zuerst, dann die übrigen in der Reihenfolge eines Batches. */
  strategien: Strategie[];
  wirkungen: Wirkung[];
  laeufe: number;
  ohne_vergleich: number;
  /** `null` im Gesamtwissen. */
  aufnahmen: number | null;
  gesamtwissen: boolean;
  vorgabe: {
    beste_mal: number;
    folge_mal: number;
    folge_anzahl: number;
    wiederholungen_hoechstens: number;
    folge_hoechstens: number;
  };
};

export type Befundwunsch = {
  /** Aus allen Läufen statt nur aus den eigenen - mit Trainerschlüssel. */
  gesamtwissen: boolean;
  /** Nur Strategien auf diesen Grundmodellen; leer: auf allen. */
  grundmodelle: string[];
  /** In der Folge wechseln sich die Grundmodelle ab. */
  gleichOft: boolean;
};

export function befund({ gesamtwissen, grundmodelle, gleichOft }: Befundwunsch): Promise<Befund> {
  const fragen = new URLSearchParams(grundmodelle.map((eins) => ['grundmodelle', eins]));
  if (gleichOft) fragen.set('gleich_oft', 'true');
  if (gesamtwissen) fragen.set('gesamtwissen', 'true');
  return anfrage<Befund>(
    `/strategien${fragen.size ? `?${fragen}` : ''}`,
    gesamtwissen ? { headers: mitSchluessel(['trainer']) } : {},
  );
}

/** Mehrere Läufe nacheinander: Jede Runde der Folge beginnt mit der besten, ihr Rest steht am Ende. */
export const beauftrageBatch = (batch: {
  beste: Bestellung;
  folge: Bestellung[];
  beste_mal: number;
  folge_mal: number;
}) =>
  anfrage<Lauf[]>('/batch', {
    ...alsJson(batch),
    headers: mitSchluessel(['trainer'], { 'Content-Type': 'application/json' }),
  });

/** Anhalten: einen wartenden sofort, einen rechnenden über den Trainer. */
export const halteAn = (jobId: string) =>
  anfrage<Lauf>(`/laeufe/${jobId}/abbruch`, { method: 'POST' });

/**
 * Einen gescheiterten oder angehaltenen Lauf neu starten. Der neue ersetzt den
 * alten; verlangt wie das Beauftragen den Trainerschlüssel.
 */
export const starteNeu = (jobId: string) =>
  anfrage<Lauf>(`/laeufe/${jobId}/neustart`, {
    method: 'POST',
    headers: mitSchluessel(['trainer']),
  });

/** Einen Lauf ersatzlos entfernen - samt Modell, nur mit Trainerschlüssel. */
export const loescheLauf = (jobId: string) =>
  anfrage<{ job_id: string; version: string; war_freigegeben: boolean }>(
    `/laeufe/${jobId}`,
    { method: 'DELETE', headers: mitSchluessel(['trainer']) },
  );

/**
 * Die Modelltabelle; ein Bereich ändert die Zahlen nicht. `vergleichMit`
 * paart jede andere Zeile gegen ein Modell - schärfer als zwei Bereiche.
 */
const modellabfrage = (intervall: string, vergleichMit: string) =>
  `?intervall=${encodeURIComponent(intervall)}&vergleich_mit=${encodeURIComponent(vergleichMit)}`;

export const grundmodell = (name: string) =>
  anfrage<Grundmodelleinzeln>(`/modelle/grundmodell/${encodeURIComponent(name)}`);

export const modelle = (intervall = 'aus', vergleichMit = '') =>
  anfrage<Modelluebersicht>(`/modelle${modellabfrage(intervall, vergleichMit)}`);

/** Dieses Modell freigeben - leere Kennung nimmt die Freigabe zurück. */
export const gibFrei = (ref: string, intervall = 'aus', vergleichMit = '') =>
  anfrage<Modelluebersicht>(
    `/modelle/freigabe${modellabfrage(intervall, vergleichMit)}`,
    alsJson({ ref }),
  );

/**
 * Die API einer anderen App - hier die von „schreiben". Sie
 * liegt unter derselben Domain, und der Zugang ist derselbe.
 */
const schreiben = api('/schreiben/api');

/**
 * Scheitert der Aufruf, gibt es `null` statt eines Fehlers: Diese App steht
 * auch ohne „schreiben" (wer nur trainiert und misst, braucht es nicht), und
 * eine Fehlermeldung für eine Karte, die dann schlicht entfällt, wäre eine
 * Warnung vor nichts.
 */
async function beiSchreiben<T>(optionen: RequestInit = {}): Promise<T | null> {
  try {
    return await schreiben.anfrage<T>('/model', optionen);
  } catch {
    return null;
  }
}

export const diktatmodell = () => beiSchreiben<Diktatmodell>();

// ── Auswertung ──────────────────────────────────────────────────────────────
//
// Wie gut verschiedene Modelle diesem Sprecher zuhören, gemessen an seinen
// eigenen Aufnahmen. Die Wege gehören „hören" (`apps/hoeren/backend/api/
// auswertung.py`): Dort liegt der Korpus, und nur „hören" schreibt ihn
// (Grundentscheidung 6) - die Messwerte stehen darin. Zwei Auskünfte, absichtlich
// getrennt: `auswertung()` liefert die Zahlen für die Kurve und wird abgefragt,
// solange die Seite offen ist; `vergleich()` liefert die Texte einer einzelnen
// Aufnahme und erst auf Klick. Die Texte in jede Abfrage zu packen hieße, bei
// jedem Takt ein Vielfaches der Zahlen zu übertragen, die gemeint sind.

export type Metrik = {
  schluessel: string;
  name: string;
  erklaerung: string;
  /** Ob ein hoher Wert der bessere ist - die Fehlerraten sind andersherum. */
  hoch_ist_gut: boolean;
  einheit: string;
  /** Feste Obergrenze der Achse; `null` heißt: nach den Daten richten. */
  obergrenze: number | null;
};

export type Laufstand = {
  laeuft: boolean;
  erledigt: number;
  gesamt: number;
  uebersprungen: number;
  aktuell: string;
  fehler: string | null;
  /** Es rechnet gerade jemand anderes - es läuft immer nur ein Lauf. */
  fremder_lauf: boolean;
};

export type Auswertungspunkt = {
  nummer: number;
  aufnahme_id: string;
  dauer_s: number;
  erstellt: string;
  /**
   * modell → maß → Wert. Fehlt ein Eintrag, ist er noch nicht
   * gerechnet. Der Server rechnet hier nichts zusammen: Welche Zahl die Kurve
   * zeigt, hängt am gewählten Maß, und die Tabelle zeigt ohnehin jede.
   */
  werte: Record<string, Record<string, number>>;
};

export type Auswertung = {
  modelle: string[];
  /**
   * Wie ein Modell heißen soll - `small` bleibt `small`, ein trainierter
   * Stand wird zu `Stand K7M2Q`. Der Schlüssel bleibt überall die rohe
   * Kennung: Sie steht so in der Datenbank, und zwei Stände desselben Laufs
   * unterscheiden sich nur darin.
   */
  beschriftungen: Record<string, string>;
  /** Stand -> sein Lauf (`LAUF_ROUTE`); Grundmodelle fehlen. */
  laeufe: Record<string, string>;
  metriken: Metrik[];
  stand: Laufstand;
  punkte: Auswertungspunkt[];
};

export type Erkennung = {
  modell: string;
  text: string;
  wer: number;
  cer: number;
  mer: number;
  wil: number;
  genauigkeit: number;
  rechenzeit_s: number;
};

export type Vergleich = {
  nummer: number;
  aufnahme_id: string;
  referenz: string;
  dauer_s: number;
  erkennungen: Erkennung[];
  /** Die Karte aus „Meine Daten", mit der Genauigkeit von `modell`. */
  aufnahme: AufsichtAufnahme;
  /** Womit „schreiben" diktiert. */
  modell: string;
  skala: Guteskala;
};

/** Die API von „hören" - dieselbe Domain, derselbe Zugang. */
const hoeren = api('/api');

export const auswertung = () => hoeren.anfrage<Auswertung>('/auswertung');

export const vergleich = (aufnahme: string) =>
  hoeren.anfrage<Vergleich>(`/auswertung/${aufnahme}`);

export const auswertungStarten = () =>
  hoeren.anfrage<Laufstand>('/auswertung/start', { method: 'POST' });

export const auswertungStoppen = () =>
  hoeren.anfrage<Laufstand>('/auswertung/stopp', { method: 'POST' });
