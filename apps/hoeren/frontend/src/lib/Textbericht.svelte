<script lang="ts">
  /**
   * Was der eben erzeugte Text von den Vorgaben einhält - nachgezählt vom
   * Server. Abweichungen stehen mit Namen da, damit jemand entscheiden kann,
   * ob sie stören.
   */
  import { erklaert } from '$ui/erklaerung';
  import type { Bericht } from './api';

  let { bericht }: { bericht: Bericht } = $props();

  const zahl = (wert: number) => wert.toLocaleString('de-DE');
  const silben = (wert: number) => `${zahl(wert)} ${wert === 1 ? 'Silbe' : 'Silben'}`;
  const geuebt = $derived(Object.entries(bericht.uebungswoerter));
</script>

<div class="karte" role="status">
  <strong
    use:erklaert={'Nachgezählt am fertigen Text. Was nach mehreren Anläufen noch abweicht, steht hier; der Text ist trotzdem angelegt. Stört es, die Quelle unten löschen und neu erzeugen.'}
  >
    Text erzeugt
  </strong>
  <ul>
    <li>
      {bericht.saetze} Sätze, {bericht.woerter} Wörter
      {#if bericht.silben_median !== null}
        · Median {silben(bericht.silben_median)}, längstes Wort {silben(bericht.silben_max)}
      {/if}
    </li>
    {#if geuebt.length}
      <li>
        Übungswort in {bericht.saetze_mit_uebungswort} von {bericht.saetze} Sätzen:
        {geuebt.map(([wort, mal]) => `${wort} ${mal}×`).join(', ')}
      </li>
    {/if}
    {#if bericht.zu_lang.length}<li>Noch zu lang: {bericht.zu_lang.join(', ')}</li>{/if}
    {#if bericht.selten.length}<li>Noch zu selten: {bericht.selten.join(', ')}</li>{/if}
  </ul>
</div>

<style>
  .karte {
    margin-top: 0.9rem;
  }
  ul {
    margin: 0.4rem 0 0;
    padding-left: 1.1rem;
    font-size: 0.9rem;
  }
</style>
