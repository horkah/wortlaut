<script lang="ts" module>
  import type { Abstand } from './api';

  /** Eine Option mit ihrem Glied im Optionscode. */
  export type Regler = {
    schluessel: string;
    code: string;
    titel: string;
    erklaerung: string;
    /** Wie viele der gezählten Modelle sie gewählt haben. */
    anzahl: number;
    /** Ob die beste Strategie sie enthält. */
    inBester: boolean;
    /** Gegen die Vorgabe ihrer Achse; `null`, solange das kein Lauf zeigt. */
    wirkung: Abstand | null;
  };
</script>

<script lang="ts">
  /**
   * Die Optionen als Equalizer: wie oft gewählt und was sie gebracht haben.
   *
   * Der Balken zählt, je Option einer aus Streifen - das Bild davon, wo schon
   * viel gerechnet ist und wo kaum etwas. Darunter ihr Glied im Optionscode,
   * ausgefüllt, wenn die beste Strategie sie enthält, und die Wirkung auf die
   * Fehler. Farbig ist sie erst, wenn ihr Bereich die Null ausschließt: Eine
   * Zahl, die auch Zufall sein kann, soll nicht wie ein Ergebnis aussehen.
   */
  import { erklaert } from '$ui/erklaerung';
  import { bereichText, prozentText, richtung } from './befund';

  let { regler, gesamt }: { regler: Regler[]; gesamt: number } = $props();

  // Wie viele Streifen ein Balken hat - einer steht für zehn Prozent. Mehr
  // Streifen auf derselben Höhe würden zu dünn, um sie noch zu trennen.
  const STREIFEN = 10;

  /** Wie viele Streifen leuchten. Wer überhaupt gewählt wurde, bekommt einen. */
  function leuchtend(anzahl: number): number {
    if (!anzahl || !gesamt) return 0;
    return Math.max(1, Math.round((anzahl / gesamt) * STREIFEN));
  }

  function blase(eintrag: Regler): string {
    if (!eintrag.wirkung) return eintrag.erklaerung;
    return (
      `${eintrag.erklaerung} Fehler gegenüber der Vorgabe: ` +
      `${prozentText(eintrag.wirkung.wert)}, ${bereichText(eintrag.wirkung)}.`
    );
  }
</script>

<div class="equalizer" role="list" aria-label="Wie oft jede Option gewählt ist und was sie bringt">
  {#each regler as eintrag (eintrag.schluessel)}
    {@const an = leuchtend(eintrag.anzahl)}
    <div
      class="regler"
      role="listitem"
      use:erklaert={{ titel: eintrag.titel, text: blase(eintrag) }}
      aria-label="{eintrag.titel}: {eintrag.anzahl} von {gesamt}"
    >
      <div class="saeule" aria-hidden="true">
        {#each { length: STREIFEN } as _, stufe}
          <span class="streifen" class:an={stufe < an} style="--stufe: {stufe / (STREIFEN - 1)}"
          ></span>
        {/each}
      </div>
      <code class="glied" class:beste={eintrag.inBester}>{eintrag.code}</code>
      <small class="wirkung {eintrag.wirkung ? richtung(eintrag.wirkung) : ''}">
        {eintrag.wirkung ? prozentText(eintrag.wirkung.wert) : ''}
      </small>
    </div>
  {/each}
</div>

<style>
  /* Alle Säulen gleich breit und im gleichen Abstand, breiter als das
     eingerahmte Glied darunter. Auf einem schmalen Gerät bricht die Reihe
     in eine zweite Zeile um, statt seitlich zu scrollen. */
  .equalizer {
    display: flex;
    flex-wrap: wrap;
    gap: 0.8rem 0.5rem;
    margin-top: 1.2rem;
  }

  .regler {
    flex: none;
    width: 2.1rem;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.4rem;
  }

  /* Von unten nach oben gefüllt: Die Streifen stehen umgekehrt im Fluss, der
     erste ist der unterste. */
  .saeule {
    width: 100%;
    display: flex;
    flex-direction: column-reverse;
    gap: 0.1rem;
  }

  .streifen {
    height: 0.2rem;
    border-radius: 1px;
    background: var(--rand);
    opacity: 0.45;
  }

  /* Nach oben kräftiger, wie bei einem Pegel - dieselbe Farbe, keine Ampel:
     Häufig ist hier weder gut noch schlecht. */
  .streifen.an {
    background: var(--akzent);
    opacity: calc(0.5 + 0.5 * var(--stufe));
  }

  .glied {
    padding: 0 0.3em;
    border: 1px solid var(--akzent);
    border-radius: 3px;
    color: var(--akzent);
    font-size: 0.8em;
    white-space: nowrap;
  }

  .glied.beste {
    background: var(--akzent);
    color: var(--hintergrund);
  }

  /* Die Zeile steht auch leer, damit die Glieder auf einer Höhe bleiben. */
  .wirkung {
    min-height: 1.3em;
    font-size: 0.7rem;
    line-height: 1.3;
    color: var(--gedaempft);
    white-space: nowrap;
  }

  .wirkung.besser {
    color: var(--akzent);
    font-weight: 600;
  }

  .wirkung.schlechter {
    color: var(--fehler);
    font-weight: 600;
  }
</style>
