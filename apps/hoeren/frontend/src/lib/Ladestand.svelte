<script lang="ts">
  /**
   * Ein Balken für eine Wartezeit, die nichts von sich meldet - ein lokales
   * Modell, das in die Karte lädt.
   *
   * Mit `erwartet` füllt er sich nach der Uhr bis knapp vor das Ende und
   * bleibt dort, bis die Arbeit fertig ist: Eine Vorhersage ist kein
   * Versprechen, und ein voller Balken, der weiterwartet, wirkte wie ein
   * Hänger. Ohne `erwartet` wandert ein Streif, und die Sekunden zählen.
   */
  let {
    text,
    seit,
    erwartet = null,
  }: { text: string; seit: number; erwartet?: number | null } = $props();

  let jetzt = $state(Date.now());
  $effect(() => {
    const uhr = setInterval(() => (jetzt = Date.now()), 250);
    return () => clearInterval(uhr);
  });

  const sekunden = $derived(Math.max(0, (jetzt - seit) / 1000));
  const anteil = $derived(erwartet ? Math.min(0.95, sekunden / erwartet) : 0);
</script>

<div class="ladestand">
  <div
    class="balken"
    class:unbestimmt={!erwartet}
    role="progressbar"
    aria-label={text}
    aria-valuemin="0"
    aria-valuemax={erwartet ?? undefined}
    aria-valuenow={erwartet ? Math.round(sekunden) : undefined}
  >
    <div style:width={erwartet ? `${anteil * 100}%` : undefined}></div>
  </div>
  <p class="stand">
    {text} …
    <span class="gedaempft">
      · {Math.floor(sekunden)} s{#if erwartet}&nbsp;/ ≈ {erwartet} s{/if}
    </span>
  </p>
</div>

<style>
  .ladestand {
    margin-top: 0.9rem;
  }
  .balken > div {
    transition: width 0.25s linear;
  }
  /* Ohne Ziel kein Füllstand: ein Streif, der hin und her wandert. */
  .balken.unbestimmt > div {
    width: 35%;
    border-radius: inherit;
    animation: wandert 1.6s ease-in-out infinite alternate;
  }
  @keyframes wandert {
    from {
      transform: translateX(-10%);
    }
    to {
      transform: translateX(195%);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .balken.unbestimmt > div {
      animation: none;
      width: 100%;
      opacity: 0.35;
    }
  }
  .stand {
    margin: 0.35rem 0 0;
    font-size: 0.85rem;
    font-variant-numeric: tabular-nums;
  }
</style>
