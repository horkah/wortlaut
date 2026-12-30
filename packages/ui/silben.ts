/**
 * Deutsche Wörter in Sprechsilben zerlegen - für die farbigen Silben
 * (`Silbentext.svelte`).
 *
 * **Warum die Trennmuster allein nicht reichen.** Sie stammen aus dem
 * Schriftsatz und trennen für das Zeilenende. Dort steht nie ein einzelner
 * Buchstabe allein: „Abend" bleibt ganz, „Theater" wird zu „Thea-ter". Wer
 * nach Silben liest, braucht „A-bend" und „The-a-ter". Drei Stufen, jede
 * bessert die vorige nach:
 *
 * 1. die Trennmuster (Paket `hyphen`, geladen in `silbenlader.svelte.ts`),
 * 2. die Regeln unten - der einzelne Vokal am Wortanfang und zwei Vokale
 *    nebeneinander, die getrennt gesprochen werden,
 * 3. die Ausnahmen aus `silben-ausnahmen.txt`. Sie stechen alles andere.
 *
 * Gerechnet wird nur für die Anzeige. Gespeichert, vorgelesen, kopiert und
 * trainiert wird immer der Text, wie er ist.
 */

/** Zerlegt ein Wort in Silben. Zusammengesetzt ergeben sie wieder das Wort. */
export type Zerleger = (wort: string) => string[];

/** Ein Stück Text: eine Silbe mit ihrer Farbe - oder das, was dazwischen steht. */
export interface Textstueck {
  text: string;
  /** 0 oder 1 im Wechsel; `null` für Leerraum, Satzzeichen und Ziffern. */
  farbe: 0 | 1 | null;
}

interface Ausnahme {
  text: string;
  /** Die Trennstellen, gezählt ab dem Anfang von `text`. */
  stellen: number[];
  vorneOffen: boolean;
  hintenOffen: boolean;
}

const VOKAL = 'aeiouyäöü';

/**
 * Ein Vokal, dann Konsonanten, die gemeinsam zur nächsten Silbe gehören, dann
 * wieder ein Vokal: „A-bend", „e-cke", „A-pril". Geprüft wird nur das erste
 * Stück aus den Mustern - „Ab-art" ist dort schon getrennt und bleibt es.
 */
const EINZELVOKAL = new RegExp(
  `^[aeiouäöü](?:sch|ch|ck|ph|th|[bcdfgkpt][lr]|gn|[bcdfghjklmnpqrstvwxzß])[${VOKAL}]`,
);

/**
 * Zwei Vokale, zwischen denen eine Silbe endet: „so-zi-al", „Vi-de-o",
 * „neu-e", „eu-ro-pä-isch". „ea" und „oa" nur am Wortende („An-dre-a"), denn
 * mittendrin sind sie meist englisch („Team", „Coach"). „-tion" und „-sion"
 * bleiben, wie die Muster sie trennen, und `qu` ist kein Vokal.
 */
const VOKALGRENZE =
  /(?<=[eaä]u|[ea]i)(?=e)|(?<=i)(?=[aäöu])|(?<=(?<!q)u)(?=a)|(?<=ä)(?=i)|(?<=e)(?=o)|(?<=(?<![tsx])i)(?=o)|(?<=[eo])(?=a$)/g;

/** `*the-a-ter*` lesen: Sterne sagen, wo noch etwas stehen darf. */
function liesAusnahme(zeile: string): Ausnahme {
  const kern = zeile.replace(/\*/g, '');
  const stellen: number[] = [];
  let text = '';
  for (const teil of kern.split('-')) {
    if (text) stellen.push(text.length);
    text += teil;
  }
  return {
    text,
    stellen,
    vorneOffen: zeile.startsWith('*'),
    hintenOffen: zeile.endsWith('*'),
  };
}

function liesAusnahmen(datei: string): Ausnahme[] {
  return datei
    .split('\n')
    .map((zeile) => zeile.replace(/#.*/, '').trim().toLowerCase())
    .filter((zeile) => zeile !== '')
    .map(liesAusnahme)
    // Das Längere zuletzt: Es ist genauer und darf das Kürzere überschreiben.
    .sort((a, b) => a.text.length - b.text.length);
}

/** Wo die Ausnahme in diesem Wort beginnt, oder -1. */
function findeAusnahme(klein: string, { text, vorneOffen, hintenOffen }: Ausnahme): number {
  if (vorneOffen && hintenOffen) return klein.indexOf(text);
  if (hintenOffen) return klein.startsWith(text) ? 0 : -1;
  if (vorneOffen) return klein.endsWith(text) ? klein.length - text.length : -1;
  return klein === text ? 0 : -1;
}

function schneide(wort: string, grenzen: Set<number>): string[] {
  const stellen = [...grenzen].filter((g) => g > 0 && g < wort.length).sort((a, b) => a - b);
  return [...stellen, wort.length].map((ende, nummer) => wort.slice(stellen[nummer - 1] ?? 0, ende));
}

/**
 * `muster` zerlegt ein kleingeschriebenes Wort nach den Trennmustern,
 * `ausnahmen` ist der Inhalt von `silben-ausnahmen.txt`.
 */
export function baueZerleger(muster: Zerleger, ausnahmen: string): Zerleger {
  const liste = liesAusnahmen(ausnahmen);
  const gemerkt = new Map<string, string[]>();

  function zerlege(wort: string): string[] {
    // Abkürzungen werden buchstabiert, nicht in Silben gelesen: „USA", „EKG".
    if (wort.length < 3 || wort === wort.toUpperCase()) return [wort];

    const klein = wort.toLowerCase();
    if (klein.length !== wort.length) return [wort];

    const grenzen = new Set<number>();
    const stuecke = muster(klein);
    let ort = 0;
    for (const stueck of stuecke) grenzen.add((ort += stueck.length));

    if (EINZELVOKAL.test(stuecke[0])) grenzen.add(1);
    for (const treffer of klein.matchAll(VOKALGRENZE)) grenzen.add(treffer.index);

    for (const ausnahme of liste) {
      const start = findeAusnahme(klein, ausnahme);
      if (start < 0) continue;
      for (let i = 1; i < ausnahme.text.length; i++) grenzen.delete(start + i);
      for (const stelle of ausnahme.stellen) grenzen.add(start + stelle);
    }
    return schneide(wort, grenzen);
  }

  return (wort) => {
    let silben = gemerkt.get(wort);
    if (!silben) gemerkt.set(wort, (silben = zerlege(wort)));
    return silben;
  };
}

/**
 * Einen Text in gefärbte Silben und das Übrige zerlegen.
 *
 * Die Farbe wechselt über Wortgrenzen hinweg weiter. Finge jedes Wort von vorn
 * an, stünden „der", „und", „ist" immer in derselben Farbe nebeneinander.
 */
export function faerbe(text: string, zerleger: Zerleger): Textstueck[] {
  const stuecke: Textstueck[] = [];
  let farbe: 0 | 1 = 0;
  // Umlaute können aus zwei Zeichen zusammengesetzt sein; danach sind sie eines.
  for (const teil of text.normalize('NFC').split(/(\p{L}+)/u)) {
    if (teil === '') continue;
    if (!/^\p{L}/u.test(teil)) {
      stuecke.push({ text: teil, farbe: null });
      continue;
    }
    for (const silbe of zerleger(teil)) {
      stuecke.push({ text: silbe, farbe });
      farbe = farbe === 0 ? 1 : 0;
    }
  }
  return stuecke;
}
