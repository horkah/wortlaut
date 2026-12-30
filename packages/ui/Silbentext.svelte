<script lang="ts">
  /**
   * Ein Text, dessen Silben abwechselnd gefärbt sind - eine Lesehilfe.
   *
   * Nur für Deutsch, denn die Trennmuster sind deutsch, und nur, solange es
   * unter „Darstellung" eingeschaltet ist. Sonst steht hier der Text, wie er
   * ist - deshalb darf jede Ansicht diese Komponente ohne Fallunterscheidung
   * benutzen.
   *
   * **Der Satz steht zweimal da.** Manche Vorlesestimmen lesen ein Wort aus
   * mehreren `<span>` stückweise. Sie bekommen den ganzen Satz, unsichtbar,
   * und die gefärbten Silben sind für sie ausgeblendet. Auswählen und
   * kopieren lässt sich nur der sichtbare.
   */
  import { einstellungen } from './einstellungen.svelte';
  import { lage } from './lage.svelte';
  import { faerbe } from './silben';
  import { ladeSilben, silben } from './silbenlader.svelte';

  let {
    text,
    sprache = lage.sprache,
  }: {
    text: string;
    /** Ohne Angabe die des Profils - nicht die der Oberfläche. */
    sprache?: string | null;
  } = $props();

  const gefragt = $derived(einstellungen.silben && sprache === 'de');

  $effect(() => {
    if (gefragt) ladeSilben();
  });

  const stuecke = $derived(
    gefragt && silben.zerleger ? faerbe(text, silben.zerleger) : null,
  );
</script>

<!-- Ohne Umbruch zwischen den Marken: Jeder Leerraum hier stünde im Wort. -->
{#if stuecke}<span class="ganz">{text}</span><span aria-hidden="true"
    >{#each stuecke as stueck, nummer (nummer)}{#if stueck.farbe === null}{stueck.text}{:else}<span
          class:a={stueck.farbe === 0}
          class:b={stueck.farbe === 1}>{stueck.text}</span
        >{/if}{/each}</span
  >{:else}{text}{/if}

<style>
  .a {
    color: var(--silbe-a);
  }

  .b {
    color: var(--silbe-b);
  }

  /* Zu hören, nicht zu sehen und nicht mitzukopieren. */
  .ganz {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
    user-select: none;
    -webkit-user-select: none;
  }
</style>
