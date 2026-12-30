<script lang="ts">
  /**
   * Eine Einheit groß, davor und dahinter je eine blass.
   *
   * Der Kontext hilft beim Verstehen des Zusammenhangs, ohne zum Ablesen zu
   * verleiten - deshalb blass, deutlich kleiner und ohne farbige Silben.
   */
  import Silbentext from './Silbentext.svelte';

  type Einheit = { id: string; text: string } | null;

  let {
    vorher,
    aktuell,
    nachher,
    schriftRem = 2,
    sprache,
  }: {
    vorher: Einheit;
    aktuell: Einheit;
    nachher: Einheit;
    /** Schriftgröße der aktuellen Einheit; einstellbar, weil die Zielgruppe
        sehr verschieden gut liest. */
    schriftRem?: number;
    /** Sprache der aktuellen Einheit; ohne Angabe die des Profils. */
    sprache?: string;
  } = $props();
</script>

<div class="vorlage">
  <p class="blass">{vorher?.text ?? ''}</p>
  <p class="aktuell" style="font-size:{schriftRem}rem"><Silbentext text={aktuell?.text ?? ''} {sprache} /></p>
  <p class="blass">{nachher?.text ?? ''}</p>
</div>

<style>
  .vorlage {
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    text-align: center;
    min-height: 10rem;
    justify-content: center;
  }
  .aktuell {
    /* Bezug für den unsichtbaren Satz in `Silbentext`. */
    position: relative;
    line-height: 1.4;
    margin: 0;
  }
  .blass {
    color: #9a9a9a;
    font-size: 1rem;
    margin: 0;
    min-height: 1.4em;
  }
</style>
