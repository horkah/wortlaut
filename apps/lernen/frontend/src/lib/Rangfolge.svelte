<script lang="ts">
  /**
   * Die Strategien, die beste zuerst - nach den Läufen dieses Sprechers oder
   * nach dem Gesamtwissen (`services/strategien.py`). Dort fehlt die WER: Sie
   * gehört immer zu einer Stimme.
   *
   * Gezeigt wird alles, was gerechnet ist, und von den Vorschlägen nur, was
   * ein Batch mitnähme. `gewaehlt` hebt hervor, was im Batch steht.
   */
  import { erklaert } from '$ui/erklaerung';
  import type { Befund, Grundmodell, Strategie } from './api';
  import { bereichText, prozentText } from './befund';

  let {
    befund,
    gewaehlt,
    jeGrundmodell = null,
    uebernimm = null,
  }: {
    befund: Befund;
    /** Wie viele Strategien nach der besten im Batch stehen. */
    gewaehlt: number;
    /** Je Grundmodell ein eigener Abschnitt - wenn sie sich im Batch abwechseln. */
    jeGrundmodell?: Grundmodell[] | null;
    /** Stellt die Optionen einer Strategie in der Bestellung ein; `null`, wo es keine gibt. */
    uebernimm?: ((strategie: Strategie) => void) | null;
  } = $props();

  const gezeigt = $derived(
    befund.strategien
      .map((strategie, stelle) => ({ strategie, stelle }))
      .filter(({ strategie, stelle }) => strategie.laeufe > 0 || stelle <= gewaehlt),
  );
  // Das Grundmodell der besten zuerst.
  const abschnitte = $derived.by(() => {
    if (!jeGrundmodell) return [{ titel: '', zeilen: gezeigt }];
    const namen = new Map(jeGrundmodell.map((modell) => [modell.schluessel, modell.name]));
    return [...new Set(gezeigt.map(({ strategie }) => strategie.grundmodell))].map(
      (schluessel) => ({
        titel: namen.get(schluessel) ?? schluessel,
        zeilen: gezeigt.filter(({ strategie }) => strategie.grundmodell === schluessel),
      }),
    );
  });

  function herkunft(strategie: Strategie): string {
    if (!strategie.laeufe) return 'noch nie gerechnet';
    const laeufe = strategie.laeufe === 1 ? '1 Lauf' : `${strategie.laeufe} Läufe`;
    if (!strategie.abstuerze) return laeufe;
    return `${laeufe}, ${strategie.abstuerze} ${strategie.abstuerze === 1 ? 'Faltung' : 'Faltungen'} abgestürzt`;
  }
</script>

<h3
  use:erklaert={`Welche Strategie ${befund.gesamtwissen ? 'insgesamt' : 'bei dieser Stimme'} bisher am wenigsten Fehler machte. Verglichen wird auf gemeinsamen Aufnahmen, und jeder Lauf zählt auch für die Strategien, mit denen er Optionen teilt. Ein einzelner guter Lauf wiegt deshalb weniger als zwei. Was noch nie gerechnet wurde, steht hinter dem Bewährten.`}
>
  Rangfolge
</h3>
{#if !befund.laeufe}
  <p class="gedaempft klein">
    Noch kein fertiger Lauf. Vorn steht die Vorgabe, dahinter, was als Nächstes lohnt.
  </p>
{/if}
<div class="rollt">
  <table>
    <thead>
      <tr>
        <th scope="col">Strategie</th>
        {#if !befund.gesamtwissen}
          <th
            scope="col"
            class="zahl"
            use:erklaert={'Die erwartete WER auf den verglichenen Aufnahmen - geschätzt aus allen Läufen, also nicht genau die Zahl eines einzelnen.'}
            >WER</th
          >
        {/if}
        <th
          scope="col"
          class="zahl"
          use:erklaert={'Wie viel mehr Fehler als die beste Strategie. Der Bereich dahinter sagt, wie sicher das ist: Schließt er die Null ein, kann der Abstand Zufall sein.'}
          >Abstand</th
        >
        <th scope="col">Läufe</th>
      </tr>
    </thead>
    {#each abschnitte as { titel, zeilen } (titel)}
      <tbody>
        {#if titel}
          <tr><th scope="rowgroup" colspan={befund.gesamtwissen ? 3 : 4} class="abschnitt">{titel}</th></tr>
        {/if}
        {#each zeilen as { strategie, stelle } (strategie.code)}
          {@const beste = stelle === 0}
          {@const dabei = stelle <= gewaehlt && !strategie.gesperrt}
          <tr class:dabei class:beste class:hinten={strategie.deutlich_schlechter || strategie.gesperrt}>
            <th scope="row">
              {#if uebernimm && !strategie.gesperrt}
                <button
                  type="button"
                  class="code"
                  title="Diese Optionen oben einstellen"
                  onclick={() => uebernimm(strategie)}>{strategie.code}</button
                >
              {:else}
                <code>{strategie.code}</code>
              {/if}
            </th>
            {#if !befund.gesamtwissen}
              <td class="zahl"
                >{strategie.wer === null ? '–' : strategie.wer.toFixed(3).replace('.', ',')}</td
              >
            {/if}
            <td class="zahl">
              {#if beste}
                die beste
              {:else}
                <span title={bereichText(strategie.abstand)}>
                  {prozentText(strategie.abstand.wert)}
                  <small class="gedaempft"
                    >[{prozentText(strategie.abstand.unten)}; {prozentText(
                      strategie.abstand.oben,
                    )}]</small
                  >
                </span>
              {/if}
            </td>
            <td>
              {herkunft(strategie)}
              {#if strategie.gesperrt}<small class="gedaempft sperre">{strategie.gesperrt}</small>{/if}
            </td>
          </tr>
        {/each}
      </tbody>
    {/each}
  </table>
</div>
{#if befund.laeufe}
  <p class="gedaempft klein">
    {befund.laeufe}
    {befund.laeufe === 1 ? 'Lauf' : 'Läufe'}{#if befund.aufnahmen !== null}, verglichen auf {befund.aufnahmen}
      Aufnahmen{/if}{#if befund.ohne_vergleich}; {befund.ohne_vergleich}
      ohne gemeinsame Aufnahmen{/if}.
  </p>
{/if}

<style>
  h3 {
    margin: 1.4rem 0 0.4rem;
    font-size: 0.95rem;
  }

  .rollt {
    overflow-x: auto;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.88rem;
  }

  th,
  td {
    padding: 0.3rem 0.6rem;
    text-align: left;
    vertical-align: baseline;
    border-bottom: 1px solid var(--rand);
  }

  thead th {
    font-weight: 600;
    font-size: 0.8rem;
    color: var(--gedaempft);
  }

  tbody th {
    font-weight: 400;
    white-space: nowrap;
  }

  .zahl {
    text-align: right;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }

  /* Auf dem Telefon der Bereich unter dem Abstand, sonst stünde die letzte
     Spalte außerhalb. */
  @media (max-width: 34rem) {
    th,
    td {
      padding: 0.3rem;
    }

    table {
      font-size: 0.8rem;
    }

    /* Lange Codes brechen am Bindestrich um. */
    tbody th {
      white-space: normal;
    }

    .zahl small {
      display: block;
      white-space: normal;
    }
  }

  /* Was im Batch steht, trägt links den Strich. */
  tbody th {
    border-left: 3px solid transparent;
  }

  .dabei th {
    border-left-color: var(--akzent);
  }

  .beste th,
  .beste td {
    font-weight: 600;
  }

  tbody .abschnitt {
    padding-top: 0.9rem;
    font-weight: 600;
    color: var(--gedaempft);
  }

  .hinten {
    color: var(--gedaempft);
  }

  .code {
    padding: 0;
    border: none;
    background: none;
    color: var(--akzent);
    font: inherit;
    font-family: ui-monospace, Menlo, Consolas, monospace;
    cursor: pointer;
  }

  .code:hover,
  .code:focus-visible {
    text-decoration: underline;
  }

  .sperre {
    display: block;
  }

  .klein {
    font-size: 0.85rem;
    margin: 0.5rem 0 0;
  }
</style>
