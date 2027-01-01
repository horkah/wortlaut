<script lang="ts">
  /**
   * Mehrere Trainings nacheinander: die beste Strategie am Anfang und am Ende,
   * dazwischen die nächstbesten (`services/strategien.py`).
   *
   * Zu sehen ist die ganze Reihe, bevor sie bestellt wird, und bestellt wird
   * genau sie - nicht, was der Server inzwischen für die Rangfolge hielte.
   */
  import { fehlertext } from '$ui/api';
  import { erklaert } from '$ui/erklaerung';
  import { beauftrageBatch, type Befund, type Grundmodell, type Strategie } from './api';
  import { alsBestellung, reihenfolge } from './befund';

  let {
    befund,
    grundmodelle,
    aktuell,
    folgeAnzahl = $bindable(),
    abgewaehlt = $bindable(),
    gleichOft = $bindable(),
    beauftragt,
  }: {
    befund: Befund;
    /** Wie viele Folgestrategien; die Rangfolge darunter hebt dieselben hervor. */
    folgeAnzahl: number;
    /** Die trainierbaren Grundmodelle. */
    grundmodelle: Grundmodell[];
    /** Ob `befund` schon zur Auswahl der Grundmodelle passt. */
    aktuell: boolean;
    /** Welche der Batch auslässt. Die Auswahl trifft der Server, mit der Rangfolge. */
    abgewaehlt: string[];
    gleichOft: boolean;
    /** Nach dem Bestellen: die Liste der Läufe neu holen. */
    beauftragt: () => Promise<void>;
  } = $props();

  // Nur der Anfang: Danach gehören die Felder dem, der sie ausfüllt.
  // svelte-ignore state_referenced_locally
  let besteMal = $state(befund.vorgabe.beste_mal);
  // svelte-ignore state_referenced_locally
  let folgeMal = $state(befund.vorgabe.folge_mal);
  let bestellt = $state(false);
  let fehler = $state('');

  const hoechstens = $derived(befund.vorgabe.wiederholungen_hoechstens);
  const bestellbar = $derived(befund.strategien.filter((strategie) => !strategie.gesperrt));
  const beste = $derived(bestellbar[0]);
  const folgeHoechstens = $derived(
    Math.min(befund.vorgabe.folge_hoechstens, bestellbar.length - 1),
  );

  /** Ein geleertes oder unmögliches Feld zählt als der nächste erlaubte Wert. */
  const grenze = (wert: number | null, unten: number, oben: number) =>
    Math.min(oben, Math.max(unten, Math.round(wert ?? unten)));

  const gilt = $derived.by(() => {
    const anzahl = grenze(folgeAnzahl, 0, folgeHoechstens);
    // Ohne Folgestrategien ist ihr Feld gesperrt und darf die beste nicht festhalten.
    const folge = anzahl ? grenze(folgeMal, 1, hoechstens) : 1;
    return {
      anzahl,
      folge,
      // Jede Runde beginnt mit der besten - seltener als die Folge kann sie nicht sein.
      beste: grenze(besteMal, folge, hoechstens),
    };
  });
  const folge = $derived(bestellbar.slice(1, 1 + gilt.anzahl));
  const reihe = $derived(reihenfolge(beste, folge, gilt.beste, gilt.folge));

  /** Nach der Eingabe steht im Feld, was gilt. */
  function pruefe() {
    const { anzahl, folge: je, beste: mal } = gilt;
    [folgeAnzahl, folgeMal, besteMal] = [anzahl, je, mal];
  }

  const uebrig = $derived(
    grundmodelle.filter((modell) => !abgewaehlt.includes(modell.schluessel)).length,
  );
  function schalte(schluessel: string) {
    abgewaehlt = abgewaehlt.includes(schluessel)
      ? abgewaehlt.filter((eins) => eins !== schluessel)
      : [...abgewaehlt, schluessel];
  }

  // Wie lange es dauert, nach den bisherigen Läufen. Was nie gerechnet wurde,
  // zählt wie die bestplatzierte Strategie auf demselben Grundmodell mit einer
  // Zeit; gibt es für eines keine, steht nichts da.
  const dauerVon = (strategie: Strategie): number =>
    strategie.dauer_s ??
    befund.strategien.find(
      (andere) => andere.grundmodell === strategie.grundmodell && andere.dauer_s !== null,
    )?.dauer_s ??
    NaN;
  const stunden = $derived(reihe.reduce((summe, eine) => summe + dauerVon(eine), 0) / 3600);

  async function bestelle() {
    bestellt = true;
    fehler = '';
    try {
      await beauftrageBatch({
        beste: alsBestellung(beste),
        folge: folge.map(alsBestellung),
        beste_mal: gilt.beste,
        folge_mal: gilt.folge,
      });
      await beauftragt();
    } catch (ursache) {
      fehler = fehlertext(ursache);
    } finally {
      bestellt = false;
    }
  }
</script>

<div class="felder">
  <label>
    <span
      use:erklaert={'Wie oft die beste Strategie drankommt. Jede Runde der Folgestrategien beginnt mit ihr; was übrig ist, steht am Ende des Batches. Zwei Läufe derselben Strategie zeigen nebenbei, wie weit der Zufall allein trägt.'}
      >Beste Strategie</span
    >
    <span class="mal">
      <input
        type="number"
        bind:value={besteMal}
        min={gilt.folge}
        max={hoechstens}
        onchange={pruefe}
      /> mal
    </span>
  </label>
  <label>
    <span
      use:erklaert={'Wie viele der nächstbesten Strategien dazukommen, nach der Rangfolge unten. Reicht sie nicht, folgen Vorschläge, die sich von der besten in einer Option unterscheiden.'}
      >Folgestrategien</span
    >
    <input
      type="number"
      bind:value={folgeAnzahl}
      min="0"
      max={folgeHoechstens}
      onchange={pruefe}
    />
  </label>
  <label>
    <span
      use:erklaert={'Wie oft jede Folgestrategie drankommt. Höchstens so oft wie die beste.'}
      >Jede davon</span
    >
    <span class="mal">
      <input
        type="number"
        bind:value={folgeMal}
        min="1"
        max={hoechstens}
        disabled={!gilt.anzahl}
        onchange={pruefe}
      /> mal
    </span>
  </label>
</div>

{#if grundmodelle.length > 1}
  <div class="modelle" role="group" aria-label="Grundmodelle">
    <span
      class="titel"
      use:erklaert={'Auf welchen Grundmodellen der Batch rechnet. Ein abgewähltes fehlt auch als beste Strategie; seine bisherigen Läufe sagen weiter etwas über die übrigen Optionen.'}
      >Grundmodelle</span
    >
    {#each grundmodelle as modell (modell.schluessel)}
      {@const an = !abgewaehlt.includes(modell.schluessel)}
      <label>
        <input
          type="checkbox"
          checked={an}
          disabled={an && uebrig === 1}
          onchange={() => schalte(modell.schluessel)}
        />
        {modell.name} <code>{modell.code}</code>
      </label>
    {/each}
    <label
      class="gleich"
      use:erklaert={'An: Die Folgestrategien verteilen sich gleichmäßig auf die gewählten Grundmodelle, von jedem die besten; die Anzahlen unterscheiden sich höchstens um eins. Aus: Es zählt allein die Rangfolge.'}
    >
      Gleich oft
      <input type="checkbox" role="switch" bind:checked={gleichOft} disabled={uebrig === 1} />
    </label>
  </div>
{/if}

<ol class="reihe-laeufe" aria-label="Reihenfolge der Trainings">
  {#each reihe as strategie, stelle (stelle)}
    <li class:beste={strategie === beste}><code>{strategie.code}</code></li>
  {/each}
</ol>

{#if fehler}
  <p class="fehler">{fehler}</p>
{/if}

<div class="reihe">
  <button class="knopf haupt" onclick={bestelle} disabled={bestellt || !aktuell}>
    {reihe.length === 1 ? '1 Training' : `${reihe.length} Trainings`} beauftragen
  </button>
  {#if !Number.isNaN(stunden)}
    <span class="gedaempft">
      etwa {stunden < 1.5 ? `${Math.round(stunden * 60)} Minuten` : `${Math.round(stunden)} Stunden`}
    </span>
  {/if}
</div>

<style>
  .felder {
    display: flex;
    flex-wrap: wrap;
    gap: 0.8rem 2rem;
  }

  .modelle {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem 1.2rem;
    margin-top: 1rem;
    font-size: 0.9rem;
  }

  .modelle .titel {
    flex-basis: 100%;
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--gedaempft);
  }

  .modelle label {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0;
    cursor: pointer;
  }

  .modelle code {
    color: var(--akzent);
    font-size: 0.85em;
  }

  .modelle .gleich {
    margin-left: auto;
  }

  .felder label {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--gedaempft);
  }

  .felder input {
    width: 4.5rem;
    font-weight: 400;
  }

  .mal {
    font-weight: 400;
  }

  .reihe-laeufe {
    display: flex;
    flex-wrap: wrap;
    gap: 0.4rem;
    margin: 1rem 0;
    padding: 0;
    list-style: none;
    counter-reset: stelle;
  }

  .reihe-laeufe li {
    counter-increment: stelle;
    padding: 0.15rem 0.5rem;
    border: 1px solid var(--rand);
    border-radius: 0.3rem;
    font-size: 0.85rem;
    white-space: nowrap;
  }

  .reihe-laeufe li::before {
    content: counter(stelle) ' ';
    color: var(--gedaempft);
    font-size: 0.8em;
  }

  .reihe-laeufe li.beste {
    border-color: var(--akzent);
    background: var(--akzent-hell);
  }
</style>
