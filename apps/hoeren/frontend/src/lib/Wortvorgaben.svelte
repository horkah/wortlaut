<script lang="ts">
  /**
   * Was ein erzeugter Text an seinen Wörtern einhalten soll: Wortschatz,
   * Übungswörter, Silben. Zugeklappt, weil die meisten Texte ohne auskommen;
   * was gesetzt ist, steht dann in der Zeile.
   */
  import { erklaert } from '$ui/erklaerung';
  import type { Vorgaben } from './api';

  let { vorgaben }: { vorgaben: Vorgaben } = $props();

  const STUFEN: Record<Vorgaben['wortschatz'], string> = {
    frei: 'nicht begrenzt',
    alltag: 'Alltag',
    einfach: 'einfach',
    sehr_einfach: 'sehr einfach',
  };

  const silben = (zahl: number) => `${zahl} ${zahl === 1 ? 'Silbe' : 'Silben'}`;

  // Der Server nimmt höchstens so viele (`api/sources.py`, `LLMAuftrag`).
  const HOECHSTENS_WOERTER = 100;
  const HOECHSTENS_ZEICHEN = 40;

  // Das Feld behält, was getippt wurde; die Liste entsteht daraus.
  let eingabe = $state((() => vorgaben.uebungswoerter.join('\n'))());

  function uebernimmWoerter() {
    vorgaben.uebungswoerter = [
      ...new Set(
        eingabe
          .split(/[\n,;]+/)
          .map((wort) => wort.trim().slice(0, HOECHSTENS_ZEICHEN))
          .filter(Boolean),
      ),
    ].slice(0, HOECHSTENS_WOERTER);
  }

  // Ein Median über der Höchstzahl ist unmöglich; die zuletzt gewählte Zahl gilt.
  function gleicheAn(geaendert: 'silben_median' | 'silben_max') {
    const { silben_median: median, silben_max: hoechstens } = vorgaben;
    if (median === null || hoechstens === null || median <= hoechstens) return;
    if (geaendert === 'silben_max') vorgaben.silben_median = hoechstens;
    else vorgaben.silben_max = median;
  }

  const gesetzt = $derived(
    [
      vorgaben.wortschatz !== 'frei' && `Wortschatz ${STUFEN[vorgaben.wortschatz]}`,
      vorgaben.uebungswoerter.length > 0 &&
        `${vorgaben.uebungswoerter.length} ${vorgaben.uebungswoerter.length === 1 ? 'Übungswort' : 'Übungswörter'}`,
      vorgaben.silben_median !== null && `Median ${silben(vorgaben.silben_median)}`,
      vorgaben.silben_max !== null && `höchstens ${silben(vorgaben.silben_max)}`,
    ].filter(Boolean),
  );
</script>

<details>
  <summary>
    Wörter und Silben
    <span class="gedaempft">· {gesetzt.length ? gesetzt.join(' · ') : 'keine Vorgaben'}</span>
  </summary>

  <label>
    <span
      use:erklaert={'Wie geläufig die Wörter sein müssen, gemessen daran, wie oft sie im Sprachgebrauch vorkommen. „Alltag“ schließt Fachwörter aus, „einfach“ lässt Wörter wie beim Gespräch am Küchentisch, „sehr einfach“ nur die geläufigsten, in ganz kurzen Sätzen. Seltenere Wörter werden ersetzt; Wörter aus dem Thema und Übungswörter bleiben erlaubt.'}
    >
      Wortschatz
    </span>
    <select bind:value={vorgaben.wortschatz}>
      {#each Object.entries(STUFEN) as [wert, name] (wert)}
        <option value={wert}>{name}</option>
      {/each}
    </select>
  </label>

  <label>
    <span
      use:erklaert={'Diese Wörter werden reihum auf die Sätze verteilt: in jedem Satz eines, jedes etwa gleich oft. Eines je Zeile oder mit Komma getrennt, am besten in der Grundform; im Text dürfen sie gebeugt stehen. Zehn Wörter kommen in einem Text von 300 Wörtern je etwa dreimal vor.'}
    >
      Übungswörter
      {#if vorgaben.uebungswoerter.length}({vorgaben.uebungswoerter.length}){/if}
    </span>
    <textarea
      rows="4"
      bind:value={eingabe}
      oninput={uebernimmWoerter}
      placeholder={'Zum Beispiel:\nSchwester\nFrühstück\nspazieren'}
    ></textarea>
  </label>

  <div class="paar">
    <label>
      <span
        use:erklaert={'Wie lang die Wörter im Mittel sind: Bei 2 hat die eine Hälfte höchstens zwei Silben, die andere mindestens zwei. Gezählt werden nur Wörter mit eigenem Inhalt, nicht „der“, „und“, „ist“ - die sind fast alle einsilbig und stehen in jedem Satz.'}
      >
        Median Silbenzahl
      </span>
      <select bind:value={vorgaben.silben_median} onchange={() => gleicheAn('silben_median')}>
        <option value={null}>aus</option>
        {#each [1, 2, 3, 4] as zahl (zahl)}
          <option value={zahl}>{zahl}</option>
        {/each}
      </select>
    </label>
    <label>
      <span
        use:erklaert={'Kein Wort soll mehr Silben haben. Bei 3 bleibt „Kartoffel“, aus „Kartoffelsuppe“ wird etwas anderes. Übungswörter sind ausgenommen.'}
      >
        Max. Silbenzahl
      </span>
      <select bind:value={vorgaben.silben_max} onchange={() => gleicheAn('silben_max')}>
        <option value={null}>aus</option>
        {#each [2, 3, 4, 5, 6] as zahl (zahl)}
          <option value={zahl}>{zahl}</option>
        {/each}
      </select>
    </label>
  </div>
</details>

<style>
  details {
    margin-bottom: 0.9rem;
  }
  summary {
    min-height: 2.75rem;
    padding: 0.6rem 0;
    cursor: pointer;
  }
  .paar {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.9rem;
    max-width: 40rem;
  }
</style>
