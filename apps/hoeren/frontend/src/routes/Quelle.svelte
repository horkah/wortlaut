<script lang="ts">
  /**
   * Textquelle wählen: entweder ein Thema, aus dem ein LLM Text erzeugt, oder
   * ein hochgeladener Text. Beides wird zu Sprecheinheiten geschnitten und
   * hinten an die Warteschlange gehängt.
   */
  import { erklaert } from '$ui/erklaerung';
  import { fehlertext } from '$ui/api';
  import Papierkorb from '$ui/Papierkorb.svelte';
  import {
    erkennungMoeglich,
    llmZustand,
    quelleAusDatei,
    quelleAusLLM,
    quelleAusText,
    quelleLoeschen,
    quelleText,
    quelleUmstellen,
    quellen,
    textErkennen,
    type Bericht,
    type Erzeugung,
    type Modellzustand,
    type Quelle,
  } from '../lib/api';
  import Ladestand from '../lib/Ladestand.svelte';
  import Textbericht from '../lib/Textbericht.svelte';
  import Wortvorgaben from '../lib/Wortvorgaben.svelte';
  import { ladeVorgaben, merkeVorgaben } from '../lib/vorgaben';
  import { gehZu, lage, setzeKiLesen, zustand } from '../lib/zustand.svelte';

  let liste = $state<Quelle[]>([]);
  let fehler = $state('');
  let laeuft = $state(false);
  /**
   * Was gerade gelesen wird - eine Datei, ein Kamerabild, eine Einfügung.
   * Ohne Knopf steht der Zustand unter dem Feld. Liest die KI und ist ihr
   * Modell noch nicht geladen, ist `erwartet` die vorhergesagte Dauer.
   */
  let lesung = $state<{ seit: number; ki: boolean; erwartet: number | null } | null>(null);

  // Die beiden lokalen Modelle: ob sie geladen sind und was das Laden dauert.
  // `null`, wo es keines gibt - dann fehlt der Hinweis, nicht der Weg.
  let llmModell = $state<Modellzustand | null>(null);
  let kiModell = $state<Modellzustand | null>(null);

  let thema = $state('');
  let altersspanne = $state('Erwachsene');
  let umfang = $state(300);
  const vorgaben = $state(ladeVorgaben(lage.sprecher ?? ''));
  let bericht = $state<Bericht | null>(null);

  /**
   * Wie weit das Sprachmodell ist, solange es an einem Text sitzt; `null`
   * sonst. `umfang` ist der des Auftrags - das Feld darf sich derweil ändern.
   */
  let erzeugung = $state<{ stand: Erzeugung; umfang: number; seit: number } | null>(null);
  const woerter = $derived(erzeugung?.stand.stufe === 'schreiben' ? erzeugung.stand.woerter : 0);
  const anteil = $derived(erzeugung ? Math.min(1, woerter / erzeugung.umfang) : 0);
  // Was das Laden des Sprachmodells dauert - nur wenn es nicht schon geladen war.
  const ladeErwartung = $derived(
    erzeugung?.stand.stufe === 'laden' && erzeugung.stand.geladen === false
      ? (erzeugung.stand.ladezeit_s ?? null)
      : null,
  );

  /**
   * Der Prüfschritt: Was gelesen oder erkannt wurde, steht hier, bis jemand
   * es übernimmt.
   *
   * `null` heißt: kein Entwurf offen, die Ansicht sieht aus wie immer. Sobald
   * etwas darin steht, tritt es an die Stelle des Formulars - es ist der
   * nächste Schritt und keine zweite Möglichkeit daneben.
   */
  let entwurf = $state<{
    text: string;
    titel: string;
    herkunft: string;
    /**
     * Die Vorlage selbst, solange der Entwurf offen ist.
     *
     * **Zum Vergleichen** - wer erkannten Text bessern soll, muss das Original
     * daneben sehen; hin- und herzuwechseln ist genau das, was der Zielperson
     * schwerfällt (Grundentscheidung 7).
     *
     * **Und auf dem iPhone noch für etwas anderes.** Apples eigene
     * Texterkennung („Live Text") ist dieser hier überlegen: Sie liest auch
     * schräg fotografierte Folien, bei denen die Zeilen zusammenlaufen. An sie
     * kommt eine Webseite nicht heran - `TextDetector` ist ausdrücklich nicht
     * standardisiert, und Safari liefert ihn nicht. Der Mensch kommt aber
     * heran: Safari bietet Live Text auf **jedem** angezeigten Bild an. Wer
     * hier lange auf das Bild drückt, kann den Text auswählen, kopieren und
     * ins Feld darunter einfügen - ohne die App zu verlassen.
     */
    bildUrl: string | null;
  } | null>(null);
  let kannErkennen = $state(false);

  // Was das Auswahlfeld annimmt. Die Bildformate kommen vom Server, denn er
  // entscheidet, was er lesen kann - und ohne Zeichenerkennung bietet die
  // Oberfläche sie gar nicht erst an.
  const TEXTFORMATE = '.txt,.md,.pdf,.epub,.docx';
  let bildformate = $state('');
  const annimmt = $derived(TEXTFORMATE + bildformate);

  async function lade() {
    liste = await quellen();
  }

  // Ob ein Bild mit KI gelesen wird: eingeschaltet und auf diesem Server möglich.
  const mitKi = $derived(kannErkennen && kiModell !== null && zustand.kiLesen);

  /**
   * Ob der Server Bilder lesen kann und ob die KI dafür geladen ist. Beim
   * Aufbau und nach jedem Lesen mit KI - Ollama gibt ein Modell nach einer
   * Pause wieder ab, dann gilt die Ladezeit erneut.
   */
  function frageErkennung() {
    erkennungMoeglich()
      .then((antwort) => {
        kannErkennen = antwort.moeglich;
        bildformate = antwort.moeglich ? ',' + antwort.formate.join(',') : '';
        kiModell = antwort.ki;
      })
      .catch(() => {
        // Keine Auskunft, keine Meldung: Dann bleibt es beim Hochladen von Text.
      });
  }

  function frageLlm() {
    llmZustand()
      .then((antwort) => (llmModell = antwort))
      .catch(() => (llmModell = null));
  }

  $effect(() => {
    frageErkennung();
    frageLlm();
  });

  /** Lesen, mit Zustand unter dem Feld. `bild` heißt: Die KI darf ran. */
  async function lies(arbeit: (ki: boolean) => Promise<unknown>, bild: boolean) {
    const ki = bild && mitKi;
    lesung = {
      seit: Date.now(),
      ki,
      erwartet: ki && kiModell && !kiModell.geladen ? kiModell.ladezeit_s : null,
    };
    await fuehreAus(() => arbeit(ki));
    lesung = null;
    if (ki) frageErkennung();
  }

  async function fuehreAus(arbeit: () => Promise<unknown>) {
    fehler = '';
    laeuft = true;
    try {
      await arbeit();
      await lade();
    } catch (ursache) {
      fehler = fehlertext(ursache);
    } finally {
      laeuft = false;
    }
  }

  const ausLLM = (ereignis: SubmitEvent) => {
    ereignis.preventDefault();
    merkeVorgaben(lage.sprecher ?? '', vorgaben);
    const auftrag = { thema, altersspanne, umfang, ...$state.snapshot(vorgaben) };
    bericht = null;
    erzeugung = { stand: { stufe: 'laden' }, umfang, seit: Date.now() };
    fuehreAus(async () => {
      try {
        const fertig = await quelleAusLLM(auftrag, (stand) => {
          if (erzeugung) erzeugung.stand = stand;
        });
        bericht = fertig.bericht ?? null;
      } finally {
        erzeugung = null;
        frageLlm();
      }
    });
  };

  /**
   * Welche Dateien vor dem Anlegen zur Ansicht kommen.
   *
   * Bilder - sie sind geraten - und PDFs: Kopfzeilen, Fußnoten und
   * Seitenzahlen will niemand vorlesen, und ob eine Textebene darin steckt,
   * zeigt erst die Ansicht. `txt`, `md`, `epub` und `docx` gehen unmittelbar.
   */
  const ZUR_ANSICHT = /\.(pdf|png|jpe?g|webp|gif|bmp|tiff?|heic|heif)$/i;

  /**
   * Aufnehmen statt hochladen - die Kamera springt unmittelbar auf.
   *
   * `capture` sagt dem Telefon, dass hier nicht aus der Mediathek gewählt,
   * sondern aufgenommen werden soll; Safari und Chrome öffnen dann die
   * Kamera-App und übergeben das fertige Bild. Es wird trotzdem eine Datei
   * daraus - nur sieht der Mensch keine Dateiauswahl, und das ist der Punkt.
   *
   * **Warum nicht `getUserMedia` mit eigenem Sucher.** Das gäbe eine Vorschau
   * in dieser Seite, und man müsste dafür einen Auslöser, eine Freigabe und
   * das Abschalten der Kamera selbst bauen. Die Kamera-App des Telefons kann
   * das alles längst besser: Sie richtet scharf, hält ruhig, zeigt einen
   * Rahmen - und die Zielperson kennt sie. Ein selbstgebauter Sucher wäre ein
   * zweiter, schlechterer.
   *
   * Aufgenommen wird sofort gelesen: Wer den Auslöser gedrückt und das Bild
   * bestätigt hat, hat damit schon zweimal ja gesagt. Ein drittes „Hochladen"
   * wäre ein Knopf ohne Frage dahinter.
   */
  let kamerabild = $state<FileList | null>(null);

  function ausKamera() {
    const aufgenommen = kamerabild?.[0];
    if (!aufgenommen) return;
    lies(async (ki) => {
      const gelesen = await textErkennen(aufgenommen, ki);
      oeffneEntwurf(gelesen.text, 'Aufnahme', gelesen.herkunft, aufgenommen);
      kamerabild = null;
    }, true);
  }

  /**
   * Gelesen wird, sobald eine Datei gewählt ist: Wer sie im Dateidialog
   * bestätigt hat, hat schon ja gesagt. Danach wird das Feld geleert, damit
   * dieselbe Datei ein zweites Mal gewählt werden kann.
   */
  const ausDatei = (ereignis: Event & { currentTarget: HTMLInputElement }) => {
    const feld = ereignis.currentTarget;
    const gewaehlt = feld.files?.[0];
    feld.value = '';
    if (!gewaehlt) return;
    if (ZUR_ANSICHT.test(gewaehlt.name)) {
      lies(async (ki) => {
        const gelesen = await textErkennen(gewaehlt, ki);
        oeffneEntwurf(gelesen.text, gewaehlt.name, gelesen.herkunft, gewaehlt);
      }, !/\.pdf$/i.test(gewaehlt.name));
    } else {
      lies(() => quelleAusDatei(gewaehlt), false);
    }
  };

  /**
   * Was aus der Zwischenablage kommt - ein Bild oder ein Schnipsel Text.
   *
   * Über das `paste`-Ereignis und nicht über `navigator.clipboard.read()`:
   * Letzteres fragt in Safari jedes Mal um Erlaubnis und gibt in Firefox
   * überhaupt keine Bilder heraus. Einfügen dagegen kann jeder Browser, es ist
   * eine Handlung des Menschen und braucht deshalb keine Rückfrage.
   */
  async function ausZwischenablage(ereignis: ClipboardEvent) {
    const daten = ereignis.clipboardData;
    if (!daten) return;

    const bild = Array.from(daten.items).find((teil) => teil.type.startsWith('image/'));
    if (bild) {
      const roh = bild.getAsFile();
      if (!roh) return;
      ereignis.preventDefault();
      // **Immer mit Namen weiterreichen.** Ein Bildschirmfoto kommt als
      // `image.png` an, ein Foto aus der Mediathek des iPhones je nach Browser
      // ohne Endung oder ganz ohne Namen - und ein Teil ohne Dateinamen ist für
      // den Server kein Anhang, sondern ein Formularfeld. Die werden bei einem
      // Megabyte abgeschnitten, und ein Foto ist größer. Genau daran scheiterte
      // es, während Bildschirmfotos durchgingen.
      const datei = roh.name
        ? roh
        : new File([roh], `einfügung.${(roh.type.split('/')[1] || 'png').split('+')[0]}`, {
            type: roh.type,
          });
      lies(async (ki) => {
        const gelesen = await textErkennen(datei, ki);
        oeffneEntwurf(gelesen.text, 'Aus der Zwischenablage', gelesen.herkunft, datei);
      }, true);
      return;
    }

    const text = daten.getData('text/plain');
    if (text.trim()) {
      ereignis.preventDefault();
      oeffneEntwurf(text, 'Aus der Zwischenablage', 'eingefügt', null);
    }
  }

  /**
   * Einen Entwurf öffnen und das Bild dazu bereitstellen.
   *
   * Die Adresse zeigt auf den Arbeitsspeicher dieses Browsers; sie wird beim
   * Schließen wieder freigegeben, sonst hielte jede Vorlage ihr Bild bis zum
   * Neuladen fest.
   */
  function oeffneEntwurf(text: string, titel: string, herkunft: string, bild: File | null) {
    schliesseEntwurf();
    entwurf = {
      text,
      titel,
      herkunft,
      bildUrl: bild ? URL.createObjectURL(bild) : null,
    };
  }

  function schliesseEntwurf() {
    if (entwurf?.bildUrl) URL.revokeObjectURL(entwurf.bildUrl);
    entwurf = null;
  }

  const uebernimm = (ereignis: SubmitEvent) => {
    ereignis.preventDefault();
    const offen = entwurf;
    if (!offen?.text.trim()) return;
    fuehreAus(async () => {
      await quelleAusText({ text: offen.text, titel: offen.titel, herkunft: offen.herkunft });
      schliesseEntwurf();
    });
  };

  const stelleUm = (quelle: Quelle) =>
    fuehreAus(() => quelleUmstellen(quelle.id, !quelle.aktiv));

  function loesche(quelle: Quelle) {
    // Gewarnt wird vorher, nicht hinterher: Die Einheiten sind fort, und bei
    // einer erzeugten Quelle kostet ein neuer Anlauf wieder Rechenzeit.
    const sicher = confirm(
      `„${quelle.titel}“ mit ${quelle.einheiten} Einheiten löschen?\n\n` +
        'Das lässt sich nicht rückgängig machen. Soll die Quelle nur aus der ' +
        'Warteschlange verschwinden, stelle sie stattdessen ab.',
    );
    if (sicher) fuehreAus(() => quelleLoeschen(quelle.id));
  }

  async function zeigeText(quelle: Quelle) {
    // Das Fenster muss vor dem `await` aufgehen: Danach gilt es dem Browser
    // nicht mehr als Folge des Klicks und wird als Popup abgefangen.
    const tab = window.open('', '_blank');
    try {
      const text = await quelleText(quelle.id);
      const adresse = URL.createObjectURL(new Blob([text], { type: 'text/plain;charset=utf-8' }));
      if (tab) tab.location.href = adresse;
      else window.open(adresse, '_blank'); // doch abgefangen: zweiter Versuch
      // Erst freigeben, wenn der Tab sie geladen hat.
      setTimeout(() => URL.revokeObjectURL(adresse), 60_000);
    } catch (ursache) {
      tab?.close();
      fehler = fehlertext(ursache);
    }
  }

  const erklaerungEigenerText = $derived(
    'txt, md, pdf, epub oder docx' +
      (kannErkennen
        ? ' - oder das Foto einer Seite, ein eingescanntes PDF, ein Bild aus der Zwischenablage. Der Text wird dann erkannt; das Kamerasymbol öffnet direkt die Kamera. Auf dem iPhone erkennt langes Drücken auf das Bild den Text oft besser, und er lässt sich kopieren und einfügen.'
        : '.') +
      (kannErkennen && kiModell
        ? ` „Mit KI lesen“ lässt ein Sprachmodell auf diesem Server (${kiModell.modell}) das Foto abschreiben. Es liest auch schräg fotografierte, gewölbte und verzerrte Vorlagen, an denen die gewöhnliche Erkennung scheitert, glättet dabei aber, was es nicht kennt: Namen, Zahlen und ungewöhnliche Schreibweisen genau prüfen. Beim ersten Bild nach einer Pause lädt das Modell erst, etwa ${kiModell.ladezeit_s} Sekunden.`
        : '') +
      ' Vor dem Übernehmen liegt der Text zum Durchsehen vor: Kopfzeilen, Seitenzahlen und Fußnoten will niemand vorlesen, und was stehen bleibt, wird vorgesprochen und nachgesprochen.',
  );

  lade();
</script>

<h2
  use:erklaert={'Ein Sprachmodell schreibt zum Thema einen Vorlesetext in geläufigen Wörtern und kurzen Sätzen. Er wird ohne Durchsicht in Einheiten geschnitten und hinten an die Aufnahmen gehängt. An das Sprachmodell gehen nur die Angaben aus diesem Formular, nie Stimme oder Aufnahmen. Das Erzeugen dauert je nach Umfang bis zu einigen Minuten, beim ersten Mal länger, weil das Modell erst geladen wird. Gefällt der Text nicht, unten unter „Vorhandene Quellen“ ansehen und löschen, dann mit genauerem Thema neu erzeugen. Eine Anleitung mit Beispielen öffnet „Hilfe“ oben rechts.'}
>
  Thema (Text vom Sprachmodell)
</h2>
<form onsubmit={ausLLM}>
  <label>
    <span
      use:erklaert={'Je genauer, desto besser: „Ein Besuch beim Hausarzt“ trägt weiter als „Arzt“. Wörter aus dem Alltag dieser Person - Namen, Orte, Hobbys, Fachwörter - lohnen sich doppelt, denn genau die soll das Modell später verstehen. Auch eine Form lässt sich nennen, etwa „als Brief“ oder „als Wetterbericht“.'}
    >
      Thema oder Stichwort
    </span>
    <input bind:value={thema} required placeholder="Zum Beispiel: Einkaufen im Wochenmarkt" />
  </label>
  <label>
    <span
      use:erklaert={'Bestimmt den Ton des Texts. Freier Text, etwa „8-12“, „Jugendliche“ oder „Senioren“. Brauchen Erwachsene einfache Wörter, besser hier „Erwachsene“ lassen und unter „Wörter und Silben“ den Wortschatz begrenzen, sonst klingt es nach Kinderbuch.'}
    >
      Altersspanne der Zielgruppe
    </span>
    <input bind:value={altersspanne} placeholder="Erwachsene, 8-12, …" />
  </label>
  <label>
    <span
      use:erklaert={'Das Sprachmodell hält die Zahl nur ungefähr ein. 300 Wörter sind etwa zwei Dutzend Sätze zum Aufnehmen. Lieber mehrere kurze Texte zu verschiedenen Themen als einen langen: Das bringt mehr verschiedene Wörter, und jeder ist schneller da.'}
    >
      Umfang (ungefähre Wortzahl)
    </span>
    <input type="number" bind:value={umfang} min="50" max="3000" step="50" />
  </label>
  <Wortvorgaben {vorgaben} />
  <div class="reihe">
    <button class="knopf haupt" type="submit" disabled={laeuft}>
      {erzeugung ? 'Wird erzeugt …' : 'Text erzeugen'}
    </button>
    {#if llmModell && !llmModell.geladen && !erzeugung}
      <span class="gedaempft ladehinweis">Sprachmodell nicht geladen · Laden ≈ {llmModell.ladezeit_s} s</span>
    {/if}
  </div>
  {#if erzeugung?.stand.stufe === 'laden'}
    <!-- Erst das Laden, nach der vorhergesagten Zeit oder mit wanderndem
         Streif; danach füllt sich der Balken mit den Wörtern. -->
    <Ladestand
      text={erzeugung.stand.geladen ? 'Sprachmodell beginnt' : 'Sprachmodell wird geladen'}
      seit={erzeugung.seit}
      erwartet={ladeErwartung}
    />
  {:else if erzeugung?.stand.stufe === 'nachbessern'}
    <Ladestand
      text={`Sätze nachbessern · Runde ${erzeugung.stand.runde} von höchstens ${erzeugung.stand.runden} · noch ${erzeugung.stand.offen}`}
      seit={erzeugung.seit}
    />
  {:else if erzeugung}
    <div class="erzeugung">
      <div
        class="balken"
        role="progressbar"
        aria-label="Text erzeugen"
        aria-valuemin="0"
        aria-valuemax={erzeugung.umfang}
        aria-valuenow={woerter}
      >
        <div style:width={`${anteil * 100}%`}></div>
      </div>
      <p class="stand">
        {woerter} / {erzeugung.umfang} Wörter
        <span class="gedaempft">· {Math.round(anteil * 100)} %</span>
      </p>
    </div>
  {/if}
  {#if bericht}<Textbericht {bericht} />{/if}
</form>

<h2 use:erklaert={erklaerungEigenerText}>Eigener Text</h2>

{#if entwurf}
  <!--
    Der Prüfschritt. Er tritt an die Stelle des Formulars und steht nicht
    daneben: Er ist der nächste Schritt und keine zweite Möglichkeit.
  -->
  {#if entwurf.herkunft === 'erkannt'}
    <p class="gedaempft">Maschinell erkannt - bitte durchsehen.</p>
  {:else if entwurf.herkunft === 'ki'}
    <p class="gedaempft">Von der KI gelesen - Namen und Zahlen genau prüfen.</p>
  {/if}
  {#if entwurf.bildUrl}
    <!--
      Die Vorlage selbst, zum Vergleichen - und auf dem iPhone zu mehr: Safari
      bietet Apples eigene Texterkennung („Live Text") auf jedem angezeigten
      Bild an. Sie liest auch schräg fotografierte Folien, an denen diese hier
      scheitert. Ein langer Druck aufs Bild, auswählen, kopieren, unten
      einfügen - ohne die App zu verlassen.
    -->
    <figure class="vorlage">
      <img src={entwurf.bildUrl} alt="Die hochgeladene Vorlage" />
    </figure>
  {/if}

  <form onsubmit={uebernimm}>
    <label>
      <span>Titel</span>
      <input bind:value={entwurf.titel} maxlength="200" />
    </label>
    <label>
      <span>Text - eine Leerzeile trennt Absätze</span>
      <textarea class="entwurf" bind:value={entwurf.text} rows="14"></textarea>
    </label>
    <div class="reihe">
      <button class="knopf haupt" type="submit" disabled={laeuft || !entwurf.text.trim()}>
        {laeuft ? 'Wird übernommen …' : 'Übernehmen'}
      </button>
      <button class="knopf" type="button" onclick={schliesseEntwurf}>Verwerfen</button>
      <span class="gedaempft">{entwurf.text.trim().length} Zeichen</span>
    </div>
  </form>
{:else}
  <!--
    Der Satz steht hier und nicht nur in der Datenschutzerklärung, weil hier
    gezögert wird: Wer einen Brief oder einen Befund abfotografiert hat,
    entscheidet in diesem Augenblick, ob er ihn hochlädt (`docs/datenschutz.md`).
  -->
  <p class="gedaempft zusage">Die Datei wird nach dem Lesen gelöscht; gespeichert wird nur der Text.</p>
  <form>
    <input type="file" accept={annimmt} onchange={ausDatei} disabled={laeuft} />
    {#if kannErkennen}
      <!--
        Klein und ohne Beschriftung, weil das Sinnbild eindeutig ist. Der Name
        steht trotzdem da, nur für Vorleseprogramme und den Mauszeiger.
      -->
      <label class="kamera" title="Mit der Kamera aufnehmen">
        <input
          type="file"
          accept="image/*"
          capture="environment"
          bind:files={kamerabild}
          onchange={ausKamera}
          disabled={laeuft}
        />
        <span class="fuervorleser">Mit der Kamera aufnehmen</span>
        <!-- Ein Kameragehäuse mit Sucherhöcker und Linse. -->
        <svg viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M4 7h3l1.6-2h6.8L17 7h3a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z"
            fill="none"
            stroke="currentColor"
            stroke-width="1.6"
            stroke-linejoin="round"
          />
          <circle cx="12" cy="13" r="3.4" fill="none" stroke="currentColor" stroke-width="1.6" />
        </svg>
      </label>
    {/if}
    {#if lesung && !lesung.ki}<span class="gedaempft">Wird gelesen …</span>{/if}
  </form>

  {#if kannErkennen && kiModell}
    <!--
      Ein Schalter und kein zweiter Knopf: Er sagt, *wie* die Bilder gelesen
      werden, die über die Felder darüber kommen - Datei, Kamera, Einfügen.
    -->
    <div class="reihe kizeile">
      <button
        class="ki"
        type="button"
        role="switch"
        aria-checked={zustand.kiLesen}
        title={zustand.kiLesen
          ? `Fotos liest ${kiModell.modell} - auch schräge und gewölbte Vorlagen`
          : 'Fotos liest Tesseract - genau bei geraden, flachen Vorlagen'}
        disabled={laeuft}
        onclick={() => setzeKiLesen(!zustand.kiLesen)}
      >
        <span class="knebel" aria-hidden="true"></span>
        <!-- Ein Funke: das gängige Zeichen für eine KI-Funktion. -->
        <svg class="funke" viewBox="0 0 24 24" aria-hidden="true">
          <path
            d="M12 3c.5 4.6 2.4 6.5 7 7-4.6.5-6.5 2.4-7 7-.5-4.6-2.4-6.5-7-7 4.6-.5 6.5-2.4 7-7z"
            fill="currentColor"
          />
          <path d="M19 15.5c.2 1.6.9 2.3 2.5 2.5-1.6.2-2.3.9-2.5 2.5-.2-1.6-.9-2.3-2.5-2.5 1.6-.2 2.3-.9 2.5-2.5z" fill="currentColor" />
        </svg>
        Mit KI lesen
      </button>
      {#if zustand.kiLesen && !kiModell.geladen && !lesung}
        <span class="gedaempft ladehinweis">KI-Modell nicht geladen · Laden ≈ {kiModell.ladezeit_s} s</span>
      {/if}
    </div>
  {/if}

  {#if lesung?.ki}
    <Ladestand
      text={lesung.erwartet ? 'KI-Modell wird geladen' : 'KI liest'}
      seit={lesung.seit}
      erwartet={lesung.erwartet}
    />
  {/if}

  <!--
    Einfügen statt Hochladen. Ein `textarea`, weil ein Feld, in das man tippen
    kann, auch das Feld ist, in das jeder Browser einfügt - ohne Erlaubnis,
    ohne Knopf, mit derselben Handbewegung wie überall sonst.
  -->
  <label class="einfuegen">
    <span>… oder hier einfügen</span>
    <textarea
      rows="2"
      placeholder={kannErkennen
        ? 'Hier hineintippen und einfügen (⌘V / Strg+V)'
        : 'Hier hineintippen und Text einfügen (⌘V / Strg+V)'}
      onpaste={ausZwischenablage}
    ></textarea>
  </label>
{/if}

{#if fehler}
  <p class="fehler">{fehler}</p>
{/if}

<h2
  use:erklaert={'Der Titel öffnet den Text, wie er in der Warteschlange steht. Abstellen nimmt die offenen Einheiten aus der Warteschlange, ohne etwas zu löschen; wieder anstellen bringt sie zurück. Löschen geht nur, solange niemand aus der Quelle aufgenommen hat.'}
>
  Vorhandene Quellen
</h2>
{#each liste as quelle (quelle.id)}
  <div class="karte zeile" class:still={!quelle.aktiv}>
    <button
      class="feld schalter"
      role="switch"
      aria-checked={quelle.aktiv}
      aria-label={quelle.aktiv ? 'Quelle abstellen' : 'Quelle wieder aufnehmen'}
      title={quelle.aktiv
        ? 'Aktiv - abstellen nimmt die Einheiten aus der Warteschlange'
        : 'Abgestellt - wieder aufnehmen stellt die Einheiten zurück'}
      disabled={laeuft}
      onclick={() => stelleUm(quelle)}
    >
      <!-- Ein- und Ausschalter: das übliche Zeichen, gefüllt wenn an. -->
      <svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor"
        stroke-width="2" stroke-linecap="round" aria-hidden="true">
        <path d="M12 3.5v8" />
        <path d="M7 6.6a7.5 7.5 0 1 0 10 0" />
      </svg>
    </button>

    <div class="mitte">
      <button class="titel" title="Text in einem neuen Tab ansehen" onclick={() => zeigeText(quelle)}>
        {quelle.titel}
      </button>
      <div class="gedaempft">
        {quelle.art} · {quelle.einheiten} Einheiten · {quelle.erstellt}
        {#if !quelle.aktiv}· abgestellt{/if}
      </div>
    </div>

    <Papierkorb
      title="Quelle löschen"
      label="Quelle {quelle.titel} löschen"
      disabled={laeuft}
      onclick={() => loesche(quelle)}
    />
  </div>
{:else}
  <p class="gedaempft">Noch keine Quelle.</p>
{/each}

{#if liste.length > 0}
  <button class="knopf haupt" onclick={() => gehZu('/aufnahme')}>Zur Aufnahme</button>
{/if}

<style>
  .erzeugung {
    margin-top: 0.9rem;
  }
  .erzeugung .balken > div {
    transition: width 0.4s ease;
  }
  /* Eine Vorhersage neben dem Knopf, kein Absatz: klein und in einer Zeile. */
  .ladehinweis {
    font-size: 0.85rem;
    font-variant-numeric: tabular-nums;
  }
  /* „Mit KI lesen": dieselbe Wippe wie „Zufällige Reihenfolge" beim Aufnehmen,
     leise, bis sie an ist - dann in der Akzentfarbe, mit Funke. */
  .kizeile {
    margin-top: 0.6rem;
  }
  .ki {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    min-height: 2.75rem;
    padding: 0 0.5rem 0 0;
    border: 0;
    background: none;
    font: inherit;
    font-size: 0.9rem;
    color: var(--gedaempft);
    cursor: pointer;
  }
  .ki:disabled {
    opacity: 0.5;
    cursor: default;
  }
  .knebel {
    position: relative;
    flex: none;
    width: 2.4rem;
    height: 1.35rem;
    border-radius: 999px;
    background: var(--rand);
    transition: background 0.15s;
  }
  .knebel::after {
    content: '';
    position: absolute;
    top: 0.15rem;
    left: 0.15rem;
    width: 1.05rem;
    height: 1.05rem;
    border-radius: 50%;
    background: #fff;
    transition: transform 0.15s;
  }
  .funke {
    width: 1.05rem;
    height: 1.05rem;
    margin-right: -0.15rem;
    opacity: 0.6;
    transition: opacity 0.15s;
  }
  .ki[aria-checked='true'] {
    color: var(--akzent);
    font-weight: 600;
  }
  .ki[aria-checked='true'] .knebel {
    background: var(--akzent);
  }
  .ki[aria-checked='true'] .knebel::after {
    transform: translateX(1.05rem);
  }
  .ki[aria-checked='true'] .funke {
    opacity: 1;
  }
  .ki:focus-visible {
    outline: 2px solid var(--akzent);
    outline-offset: 2px;
  }
  .stand {
    margin: 0.35rem 0 0;
    font-size: 0.85rem;
    font-variant-numeric: tabular-nums;
  }
  /* Ein Knopf in Knopfgröße, nur eben quadratisch: Er wird mit demselben
     Daumen getroffen wie der daneben, nicht mit einer Zeigefingerspitze. Das
     Dateifeld darin bleibt unsichtbar, aber anklickbar - ein `display: none`
     nähme ihm auch die Tastaturbedienung. */
  .kamera {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.9rem;
    height: 2.9rem;
    margin: 0;
    border: 1px solid var(--akzent);
    border-radius: 0.4rem;
    color: var(--akzent);
    background: #fff;
    cursor: pointer;
    vertical-align: middle;
  }
  .kamera:focus-within {
    outline: 2px solid var(--akzent);
    outline-offset: 2px;
  }
  .kamera input {
    position: absolute;
    width: 1px;
    height: 1px;
    opacity: 0;
    pointer-events: none;
  }
  .kamera svg {
    width: 1.5rem;
    height: 1.5rem;
  }
  /* Nur für Vorleseprogramme - sichtbar wäre es die Beschriftung, die dieser
     Knopf gerade nicht haben soll. */
  .fuervorleser {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }
  /* Eine Zusage, keine Fußnote: abgesetzt. */
  .zusage {
    border-left: 3px solid var(--akzent);
    padding-left: 0.6rem;
    margin-bottom: 1rem;
  }
  /* Hoch genug, um Schrift darauf zu erkennen, und begrenzt, damit das
     Prüffeld nicht aus dem Bild rutscht. */
  .vorlage {
    margin: 0 0 1rem;
  }
  .vorlage img {
    display: block;
    width: 100%;
    max-height: 45vh;
    object-fit: contain;
    border-radius: 0.4rem;
    background: var(--gedaempft);
  }
  /* Der Entwurf ist zum Lesen da, nicht zum Überfliegen: volle Breite und
     Zeilen, die nicht kleben. */
  .entwurf {
    width: 100%;
    max-width: none;
    line-height: 1.45;
  }
  /* Die Einfügefläche bleibt klein - sie ist ein Ziel, kein Schreibfeld. */
  .einfuegen textarea {
    width: 100%;
    max-width: none;
  }
  /* Schalter - Titel - Löschen. Die Mitte nimmt den Platz, die beiden Felder
     behalten ihre Größe, auch wenn der Titel lang ist. */
  .zeile {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .mitte {
    flex: 1;
    min-width: 0; /* sonst sprengt ein langer Titel die Zeile */
  }

  /* Beide Felder gleich groß und quadratisch: 2,75rem sind bei üblicher
     Grundschrift 44 px - das Maß, das ein Finger sicher trifft. */
  .feld {
    flex: none;
    display: grid;
    place-items: center;
    width: 2.75rem;
    height: 2.75rem;
    padding: 0;
    border: 1px solid var(--rand);
    border-radius: 0.5rem;
    background: none;
    color: var(--gedaempft);
    cursor: pointer;
  }

  .feld:disabled {
    opacity: 0.5;
    cursor: default;
  }

  /* Eingeschaltet ist der Normalfall und darf ruhig zu sehen sein. */
  .schalter[aria-checked='true'] {
    border-color: var(--akzent);
    background: var(--akzent-hell);
    color: var(--akzent);
  }

  /* Der Titel ist der Weg zum Text - als Knopf, damit der Token mitgeht,
     aber wie ein Verweis anzusehen. */
  .titel {
    display: block;
    max-width: 100%;
    padding: 0;
    border: 0;
    background: none;
    font: inherit;
    font-weight: 600;
    text-align: left;
    color: var(--akzent);
    text-decoration: underline;
    text-underline-offset: 0.15em;
    cursor: pointer;
    overflow-wrap: anywhere;
  }

  /* Abgestellt: sichtbar, aber erkennbar außer Dienst. */
  .still {
    opacity: 0.6;
  }
</style>
