<script lang="ts">
  /**
   * Läufe beauftragen und ihnen zusehen - darüber, worauf sie lernen
   * (`lib/Aufteilung.svelte`).
   *
   * Wenige Achsen mit wenigen Werten, alles andere im Rezept. Jede Achse ist
   * ein Glied im Optionscode (`wortlaut/laeufe.optionscode`), der einen Lauf
   * überall benennt.
   *
   * Die Liste fragt im Takt nach, damit der Balken ohne Neuladen wächst - auch
   * für Aufträge aus einem anderen Reiter.
   *
   * Fertige Läufe stehen als Modelle in der Modelltafel; hier nur, was noch
   * arbeitet oder scheiterte.
   */
  import { erklaert } from '$ui/erklaerung';
  import { fehlertext } from '$ui/api';
  import { onMount } from 'svelte';
  import {
    beauftrage as beauftrageLauf,
    befund as ladeBefund,
    halteAn,
    starteNeu,
    laeufe as ladeLaeufe,
    type Befund,
    type Befundwunsch,
    type Grundmodell,
    type Lauf,
    type Laufliste,
    type Strategie,
    type Wahl,
  } from '../lib/api';
  import Papierkorb from '$ui/Papierkorb.svelte';
  import Aufteilung from '../lib/Aufteilung.svelte';
  import Batch from '../lib/Batch.svelte';
  import Equalizer, { type Regler } from '../lib/Equalizer.svelte';
  import Rangfolge from '../lib/Rangfolge.svelte';
  import { darfLoeschen, loescheNachRueckfrage } from '../lib/laufloeschen';
  import {
    gesamtwissen,
    setzeGesamtwissen,
    setzeTrainingswahl,
    trainingswahl,
  } from '../lib/trainingswahl';
  import { LAUF_ROUTE, gehZu, lage } from '../lib/zustand.svelte';
  import { ZUGANGSDATEN_PFAD } from '$ui/apps';
  import { zeitpunkt } from '$ui/zeit';

  // Während gerechnet wird, soll der Balken mitwachsen - aber ein Takt von
  // einer Sekunde brächte nichts: Ein Trainingsschritt dauert länger.
  const TAKT_LAEUFT = 3000;
  const TAKT_RUHT = 20000;

  let daten = $state<Laufliste | null>(null);
  let fehler = $state('');
  let bestellt = $state('');
  // Welcher Lauf gerade gelöscht wird - der Knopf sperrt sich so lange selbst.
  let loescht = $state('');

  // Die Wahl übersteht einen Reiterwechsel (`lib/trainingswahl.ts`).
  const gemerkt = trainingswahl();
  let grundmodell = $state(gemerkt.grundmodell);
  let methode = $state(gemerkt.methode);
  let loraZiele = $state(gemerkt.loraZiele);
  let loraRang = $state(gemerkt.loraRang);
  let auswahl = $state(gemerkt.auswahl);
  let korrekturgewicht = $state(gemerkt.korrekturgewicht);
  let selbsttraining = $state(gemerkt.selbsttraining);
  let abschluss = $state(gemerkt.abschluss);
  let augmentierung = $state(gemerkt.augmentierung);
  let dauer = $state(gemerkt.dauer);
  let steuerung = $state(gemerkt.steuerung);
  let fenster = $state(gemerkt.fenster);
  let tempowahl = $state(gemerkt.tempowahl);
  let kontext = $state(gemerkt.kontext);

  $effect(() => {
    setzeTrainingswahl({
      grundmodell,
      methode,
      loraZiele,
      loraRang,
      auswahl,
      korrekturgewicht,
      selbsttraining,
      abschluss,
      augmentierung,
      dauer,
      steuerung,
      fenster,
      tempowahl,
      kontext,
    });
  });

  /**
   * Welche Methoden das gewählte Grundmodell verträgt.
   *
   * Der Server sagt es je Grundmodell mit; die Seite führt keine eigene Liste.
   * Steht die Wahl auf einer Kombination, die es nicht gibt - etwa weil beim
   * letzten Besuch ein anderes Grundmodell gewählt war -, rückt die Methode auf
   * die erste zurück, die geht.
   */
  const gewaehltesGrundmodell = $derived(
    daten?.grundmodelle.find((g) => g.schluessel === (grundmodell || daten?.basismodell)),
  );
  const erlaubteMethoden = $derived(
    gewaehltesGrundmodell?.methoden ?? (daten?.methoden ?? []).map((m) => m.schluessel),
  );

  $effect(() => {
    if (erlaubteMethoden.length && !erlaubteMethoden.includes(methode)) {
      methode = erlaubteMethoden[0];
    }
  });

  // Ziele und Rang gibt es nur mit LoRA; bei vollem Training gehen die
  // Vorgaben hinaus, die gemerkte Wahl bleibt für den nächsten LoRA-Lauf.
  const mitLora = $derived(methode === 'lora');
  const bestellteZiele = $derived(mitLora ? loraZiele : 'qv');
  const bestellterRang = $derived(mitLora ? loraRang : '32');

  // Welche Zusätze mit dem Grundmodell auf die Karte passen - wie bei den
  // Methoden sagt es der Server. Passt die Wahl nicht, rückt erst der Rang
  // nach, dann die Ziele.
  const erlaubteLora = $derived(gewaehltesGrundmodell?.lora ?? []);
  const loraGeht = (ziele: string, rang: string) =>
    !erlaubteLora.length || erlaubteLora.includes(`${ziele}/${rang}`);
  $effect(() => {
    if (!mitLora || !erlaubteLora.length || loraGeht(loraZiele, loraRang)) return;
    const gleicheZiele = erlaubteLora.find((wahl) => wahl.startsWith(`${loraZiele}/`));
    [loraZiele, loraRang] = (gleicheZiele ?? erlaubteLora[0]).split('/');
  });
  // Beauftragen und Neustarten verlangen den Trainerschlüssel. Eingetragen
  // wird er unter „Zugangsdaten", ob er gilt, sagt der Server
  // (`$ui/schluessel.svelte`).
  const darfTrainieren = $derived(lage.trainieren === 'gilt');

  // Einen Lauf bestellen oder mehrere nacheinander. Den Batch gibt es nur mit
  // Trainerschlüssel: Ohne ihn gäbe es darin nichts zu tun.
  let gewaehlteArt = $state<'einzeln' | 'batch'>('einzeln');
  const art = $derived(darfTrainieren ? gewaehlteArt : 'einzeln');

  // Worauf sich Equalizer, Anteile, Rangfolge und Batch stützen: auf die Läufe
  // dieser Stimme oder auf alle. Auch das nur mit Trainerschlüssel.
  let gesamtGewaehlt = $state(gesamtwissen());
  const gesamt = $derived(darfTrainieren && gesamtGewaehlt);
  $effect(() => setzeGesamtwissen(gesamtGewaehlt));

  // Welche Grundmodelle der Batch auslässt und ob sich die übrigen in der Folge
  // abwechseln. Für ein einzelnes Training gilt beides nicht.
  let abgewaehlt = $state<string[]>([]);
  let gleichOft = $state(false);
  const batchmodelle = $derived(
    (daten?.grundmodelle ?? []).filter((modell) => modell.methoden.length),
  );
  // Als Text: So fragt der Effekt unten nur neu, wenn sich am Wunsch etwas ändert.
  const wunsch = $derived.by(() => {
    const grundmodelle = batchmodelle
      .map((modell) => modell.schluessel)
      .filter((schluessel) => !abgewaehlt.includes(schluessel));
    const gefiltert = art === 'batch' && grundmodelle.length < batchmodelle.length;
    return JSON.stringify({
      gesamtwissen: gesamt,
      grundmodelle: gefiltert ? grundmodelle : [],
      gleichOft: art === 'batch' && gleichOft && grundmodelle.length > 1,
    } satisfies Befundwunsch);
  });

  // Was die Läufe über die Strategien sagen - neu geholt, sobald einer endet
  // oder Aufnahmen dazukommen, nicht im Takt der Liste.
  let geholt = $state<Befund | null>(null);
  // Fällt der Schlüssel weg, verschwindet das Gesamtwissen sofort, nicht erst
  // mit der nächsten Antwort.
  const befund = $derived(geholt?.gesamtwissen && !darfTrainieren ? null : geholt);
  // Auf welchen Wunsch `geholt` antwortet - bis beides passt, wird kein Batch bestellt.
  let geholtFuer = $state('');
  const abwechselnd = $derived(!!geholtFuer && (JSON.parse(geholtFuer) as Befundwunsch).gleichOft);
  let befundFehler = $state('');
  let folgeAnzahl = $state(0);
  let folgeVorbelegt = false;
  // Nur die jüngste Anfrage zählt - beim Umschalten können sie sich überholen.
  let befundAnfrage = 0;
  const beendete = $derived(
    daten?.bereit
      ? [
          daten.aufnahmen_jetzt,
          ...daten.laeufe
            .filter((lauf) => lauf.status === 'fertig' || lauf.status === 'gescheitert')
            .map((lauf) => lauf.job_id),
        ].join()
      : '',
  );
  $effect(() => {
    if (!beendete) return;
    const gefragt = wunsch;
    const wie: Befundwunsch = JSON.parse(gefragt);
    const nummer = ++befundAnfrage;
    ladeBefund(wie)
      .then((neu) => {
        if (nummer !== befundAnfrage) return;
        if (!folgeVorbelegt) folgeAnzahl = neu.vorgabe.folge_anzahl;
        folgeVorbelegt = true;
        geholt = neu;
        geholtFuer = gefragt;
        befundFehler = '';
      })
      .catch((ursache) => {
        if (nummer !== befundAnfrage) return;
        befundFehler = fehlertext(ursache);
        // Neben dem Schalter stünde sonst das Ergebnis der anderen Stellung.
        if (geholt?.gesamtwissen !== wie.gesamtwissen) geholt = null;
      });
  });

  const laeufe = $derived(daten?.laeufe ?? []);
  const arbeitet = $derived(laeufe.some((lauf) => lauf.status === 'laeuft'));
  const wartend = $derived(laeufe.filter((lauf) => lauf.status === 'wartet').length);

  // Was hier als Karte steht: alles außer den fertigen Läufen - die sind
  // Modelle und stehen in der Modelltafel, samt Weg in die Einzelansicht.
  // Die rechnenden und wartenden zuerst, danach gescheiterte und
  // zurückgenommene. Die wartenden in der Reihenfolge, in der sie drankommen,
  // die übrigen in der des Servers.
  const RANG: Record<string, number> = { laeuft: 0, wartet: 1 };
  const offeneLaeufe = $derived(
    laeufe
      .filter((lauf) => lauf.status !== 'fertig')
      .map((lauf, stelle) => ({ lauf, stelle }))
      .sort(
        (a, b) =>
          (RANG[a.lauf.status] ?? 2) - (RANG[b.lauf.status] ?? 2) ||
          (a.lauf.status === 'wartet'
            ? a.lauf.job_id.localeCompare(b.lauf.job_id)
            : a.stelle - b.stelle),
      )
      .map(({ lauf }) => lauf),
  );

  /**
   * Wie oft jede Option gewählt ist - über die Modelle der Modelltafel und die
   * Läufe, die gerade rechnen oder darauf warten.
   *
   * Ein Lauf zählt, wenn ein Stand aus ihm hervorging (`stand`), denn genau
   * die stehen in der Modelltafel; ein gescheiterter oder zurückgenommener
   * zählt nicht. Die Optionen sind die mit einem Glied im Optionscode, in
   * dessen Reihenfolge - eine Vorgabe hat keins und steht hier nicht.
   *
   * Der Anteil bezieht sich auf alle gezählten Modelle: Jede Achse summiert
   * sich damit zu höchstens hundert, und was fehlt, stand auf der Vorgabe.
   *
   * Im Gesamtwissen zählt der Server, und zwar die ausgewerteten Läufe
   * (`befund.wirkungen`): Einzelne Läufe anderer sieht diese Seite nie.
   */
  const gezaehlt = $derived(
    laeufe.filter(
      (lauf) => lauf.stand !== null || lauf.status === 'laeuft' || lauf.status === 'wartet',
    ),
  );

  /**
   * Was eine Achse entscheidet - an ihrer Überschrift. Was die einzelne Wahl
   * bedeutet, sagt der Server (`erklaerung` je Wahl, `api/laeufe.py`); sie
   * steht an der Option und an ihrem Balken im Equalizer.
   */
  const ACHSE: Record<string, string> = {
    Grundmodell:
      'Das unveränderte Whisper, von dem der Lauf ausgeht. Größer versteht von Haus aus mehr, rechnet aber langsamer - im Training und bei jedem Diktat. Was mit welcher Methode auf die Karte passt, entscheidet ihr Speicher.',
    Methode: 'Wie viel vom Grundmodell sich ändern darf.',
    'LoRA-Ziele':
      'Wo der LoRA-Zusatz sitzt. Encoder gegen Decoder beantwortet eine inhaltliche Frage: Abweichende Aussprache ist ein Encoder-, abweichender Wortschatz ein Decoder-Problem. Nur mit LoRA.',
    'LoRA-Rang':
      'Wie groß der LoRA-Zusatz ist. α wächst mit dem Rang, damit ein kleinerer Rang nicht zugleich eine größere Lernrate heißt. Nur mit LoRA.',
    Auswahl: 'Auf welchen Aufnahmen der Lauf lernt und gemessen wird.',
    Korrekturen:
      'Wie stark Texte aus „schreiben“ zählen, die beim Diktieren bestätigt wurden. Sie sind die Quelle, die im Betrieb nicht versiegt, aber unsicherer als eine Aufnahme nach Vorlage.',
    Selbsttraining: 'Ob auch Diktate mitlernen, deren Text nie bestätigt wurde.',
    Epochen: 'Wie lange trainiert wird.',
    Steuergröße:
      'Woran der beste Zwischenstand, der Schluss beim Early Stopping und das α von WiSE-FT gewählt werden. Je feiner an der Validierung gewählt wird, desto optimistischer wird ihre Zahl.',
    Fenster: 'Wie viel Audio der Encoder im Training sieht. Ausgeliefert wird immer mit 30 Sekunden.',
    Augmentierung:
      'Wie die Lernproben in jedem Durchgang neu abgewandelt werden, damit das Modell die Stimme lernt und nicht die Aufnahmen. Die Validierung bleibt unverändert.',
    Tempo:
      'Ob vorgespult wird. Verlangsamte Sprache versteht Whisper vorgespult oft besser. Der Faktor gehört zum Modell: „schreiben“ spult beim Diktieren genauso vor.',
    Abschluss:
      'Was am Ende mit den Gewichten geschieht. Steht das Ergebnis schlechter da als der Anfang, gilt der Anfang.',
    Kontext:
      'Ob jede Erkennung mit einer Liste der Wörter beginnt, die für diese Person einschlägig sind. Die einzige Wahl ohne Training: Sie wirkt beim Hören, überall, wo der Stand hört.',
  };

  // Je Achse ihr Titel, ihr Feld im Auftrag, was zur Wahl steht und was ein
  // Lauf oder eine Strategie gewählt hat.
  type Achse = {
    titel: string;
    feld: string;
    wahlen: (Wahl | Grundmodell)[];
    wert: (lauf: Lauf) => string;
  };

  const achsen = $derived.by((): Achse[] => {
    if (!daten) return [];
    const achse = (
      titel: string,
      feld: string,
      wahlen: (Wahl | Grundmodell)[],
      wert: (lauf: Lauf) => string,
    ): Achse => ({ titel, feld, wahlen, wert });
    return [
      achse('Grundmodell', 'grundmodell', daten.grundmodelle, (lauf) => lauf.basismodell),
      achse('Methode', 'methode', daten.methoden, (lauf) => lauf.methode),
      achse('LoRA-Ziele', 'lora_ziele', daten.lora_ziele, (lauf) => lauf.lora_ziele),
      achse('LoRA-Rang', 'lora_rang', daten.lora_raenge, (lauf) => lauf.lora_rang),
      achse('Auswahl', 'auswahl', daten.auswahlen, (lauf) => lauf.auswahl),
      achse('Korrekturen', 'korrekturgewicht', daten.korrekturgewichte, (lauf) => lauf.korrekturgewicht),
      achse('Selbsttraining', 'selbsttraining', daten.selbsttraininge, (lauf) => lauf.selbsttraining),
      achse('Epochen', 'dauer', daten.dauern, (lauf) => lauf.dauer),
      achse('Steuergröße', 'steuerung', daten.steuerungen, (lauf) => lauf.steuerung),
      achse('Fenster', 'fenster', daten.fenster, (lauf) => lauf.fenster),
      achse('Augmentierung', 'augmentierung', daten.augmentierungen, (lauf) => lauf.augmentierung),
      achse('Tempo', 'tempowahl', daten.tempi, (lauf) => lauf.tempowahl),
      achse('Abschluss', 'abschluss', daten.abschluesse, (lauf) => lauf.abschluss),
      achse('Kontext', 'kontext', daten.kontexte, (lauf) => lauf.kontext),
    ];
  });

  // Feld und Wert → was die Auswertung zu dieser Option sagt.
  const wirkungen = $derived(
    new Map(
      (befund?.wirkungen ?? []).map((wirkung) => [`${wirkung.feld}/${wirkung.wert}`, wirkung]),
    ),
  );

  /** Wie viele gezählte Modelle jede Option gewählt haben, die Vorgaben eingeschlossen. */
  const anzahlen = $derived(
    new Map(
      achsen.flatMap(({ titel, feld, wahlen, wert }) =>
        wahlen.map((wahl): [string, number] => [
          `${titel}/${wahl.schluessel}`,
          befund?.gesamtwissen
            ? (wirkungen.get(`${feld}/${wahl.schluessel}`)?.laeufe ?? 0)
            : gezaehlt.filter((lauf) => wert(lauf) === wahl.schluessel).length,
        ]),
      ),
    ),
  );
  const anzahlGesamt = $derived(befund?.gesamtwissen ? befund.laeufe : gezaehlt.length);

  // Nur eine gerechnete ist die beste; ohne Lauf steht vorn bloß die Vorgabe.
  const beste = $derived(befund?.strategien[0]?.laeufe ? befund.strategien[0] : undefined);

  const regler = $derived(
    achsen.flatMap(({ titel, feld, wahlen }): Regler[] =>
      wahlen
        .filter((wahl) => wahl.code)
        .map((wahl) => ({
          schluessel: `${titel}/${wahl.schluessel}`,
          code: wahl.code,
          titel: `${titel}: ${wahl.name}`,
          erklaerung: wahl.erklaerung,
          anzahl: anzahlen.get(`${titel}/${wahl.schluessel}`) ?? 0,
          inBester: beste?.[feld as keyof Strategie] === wahl.schluessel,
          wirkung: wirkungen.get(`${feld}/${wahl.schluessel}`)?.abstand ?? null,
        })),
    ),
  );

  /**
   * Derselbe Anteil wie im Equalizer, als ganze Prozent hinter der Option -
   * auch hinter einer Vorgabe, die keinen Balken hat. Leer, solange nichts
   * gezählt ist: „0 %" hinter allem sagte nichts.
   */
  function prozent(achse: string, wahl: Wahl | Grundmodell): string {
    if (!anzahlGesamt) return '';
    const anzahl = anzahlen.get(`${achse}/${wahl.schluessel}`) ?? 0;
    return `${Math.round((anzahl / anzahlGesamt) * 100)}\u00a0%`;
  }

  /** Eine Strategie aus der Rangfolge in die Bestellung stellen. */
  function uebernimm(strategie: Strategie) {
    grundmodell = strategie.grundmodell === daten?.basismodell ? '' : strategie.grundmodell;
    methode = strategie.methode;
    loraZiele = strategie.lora_ziele;
    loraRang = strategie.lora_rang;
    auswahl = strategie.auswahl;
    korrekturgewicht = strategie.korrekturgewicht;
    selbsttraining = strategie.selbsttraining;
    abschluss = strategie.abschluss;
    augmentierung = strategie.augmentierung;
    dauer = strategie.dauer;
    steuerung = strategie.steuerung;
    fenster = strategie.fenster;
    tempowahl = strategie.tempowahl;
    kontext = strategie.kontext;
  }

  /**
   * Welche Bestellungen schon gerechnet sind, mit allen Achsen - für den Satz
   * neben dem Knopf. Wer denselben Lauf mit einem anderen Abschluss bestellt,
   * hat etwas Neues bestellt und soll nicht lesen, das sei schon gerechnet.
   * Jede Achse kommt vom Server, fehlt sie im Auftrag, mit ihrer Vorgabe.
   */
  const gerechnetGenau = $derived(
    new Set(
      laeufe
        .filter((lauf) => lauf.status === 'fertig')
        .map(
          (lauf) =>
            [
              lauf.basismodell,
              lauf.methode,
              lauf.lora_ziele,
              lauf.lora_rang,
              lauf.rauschkopie ? 'A' : '',
              lauf.auswahl,
              lauf.korrekturgewicht,
              lauf.selbsttraining,
              lauf.abschluss,
              lauf.augmentierung,
              lauf.dauer,
              lauf.steuerung,
              lauf.fenster,
              lauf.tempowahl,
              lauf.kontext,
            ].join('/'),
        ),
    ),
  );

  /**
   * Die gerade eingestellte Bestellung als Schlüssel - dieselbe Form wie in
   * `gerechnetGenau`.
   *
   * Mit Grundmodell - sonst gälte eine `medium`-Bestellung nach einem
   * `small`-Lauf als „schon gerechnet".
   */
  const bestellschluessel = $derived(
    [
      grundmodell || daten?.basismodell || '',
      methode,
      bestellteZiele,
      bestellterRang,
      '',
      auswahl,
      korrekturgewicht,
      selbsttraining,
      abschluss,
      augmentierung,
      dauer,
      steuerung,
      fenster,
      tempowahl,
      kontext,
    ].join('/'),
  );

  const STUFEN: Record<string, string> = {
    vorbereiten: 'wird vorbereitet',
    kernauswahl: 'Kernauswahl: das freigegebene Modell hört, was ihm fehlt',
    selbsttraining: 'Selbsttraining: das freigegebene Modell beschriftet Diktate',
    laden: 'Modell wird geladen',
    tempowahl: 'sucht die Geschwindigkeit',
    training: 'trainiert',
    abschluss: 'die Gewichte werden abgeschlossen',
    sichern: 'wird gesichert',
    umwandeln: 'wird umgewandelt',
    bewerten: 'misst die zurückgehaltene Faltung',
    mitteln: 'mittelt die Faltungsmodelle',
  };

  /**
   * Welches Training gerade läuft - jede Faltung durchläuft dieselben Stufen.
   */
  function wobei(lauf: Lauf): string {
    const stufe = STUFEN[lauf.stufe] ?? lauf.stufe;
    if (lauf.status !== 'laeuft') return stufe;
    // Vor der ersten Faltung gibt es noch kein „wo" - ohne das stünde hier
    // „Endmodell", denn auch dort ist die Faltung `null`.
    if (lauf.stufe === 'vorbereiten') return stufe;
    if (lauf.stufe === 'kernauswahl') return `${stufe} (${lauf.kern_offen} Aufnahmen)`;
    if (lauf.stufe === 'selbsttraining') return stufe;
    // `faltung === null`: das Endmodell, das Mittel der Faltungen.
    const wo =
      lauf.faltung === null
        ? 'Endmodell'
        : `Faltung ${lauf.faltung + 1} von ${lauf.faltungen_gesamt}`;
    return `${wo} · ${stufe}`;
  }

  /**
   * Wie lange ein Lauf schon stillsteht, für Menschen.
   *
   * Grob mit Absicht: Minuten oder Stunden, keine Sekunden.
   */
  function stillstand(sekunden: number | null): string {
    const s = sekunden ?? 0;
    if (s < 5400) return `${Math.round(s / 60)} Minuten`;
    const stunden = s / 3600;
    return stunden < 48
      ? `${Math.round(stunden)} Stunden`
      : `${Math.round(stunden / 24)} Tagen`;
  }

  const STATUS: Record<string, string> = {
    wartet: 'wartet auf den Trainer',
    laeuft: 'läuft',
    fertig: 'fertig',
    gescheitert: 'gescheitert',
    abgebrochen: 'angehalten',
  };

  /** `1.75` → `1,75×`, `2` → `2×`. Ohne Nullen, die niemand liest. */
  function tempoText(faktor: number): string {
    return `${faktor.toFixed(2).replace(/0+$/, '').replace(/\.$/, '').replace('.', ',')}×`;
  }

  /**
   * Die Geschwindigkeit, mit der ein Lauf rechnet - ein Ergebnis, keine Option,
   * und deshalb nicht im Optionscode.
   */
  function tempoErgebnis(lauf: Lauf): string {
    if (lauf.tempowahl !== 'aus') {
      if (lauf.tempo === null) return 'Tempo wird ermittelt';
      return `Tempo ${tempoText(lauf.tempo)}${lauf.tempo_endgueltig ? '' : ' (vorläufig)'}`;
    }
    return lauf.tempo !== null && lauf.tempo !== 1 ? `Tempo ${tempoText(lauf.tempo)}` : '';
  }

  async function hole() {
    try {
      daten = await ladeLaeufe();
      fehler = '';
    } catch (ursache) {
      fehler = fehlertext(ursache);
    }
  }

  async function bestelle() {
    bestellt = 'laeuft';
    try {
      await beauftrageLauf(
        {
          methode,
          lora_ziele: bestellteZiele,
          lora_rang: bestellterRang,
          auswahl,
          korrekturgewicht,
          selbsttraining,
          abschluss,
          augmentierung,
          dauer,
          steuerung,
          fenster,
          tempowahl,
          kontext,
          grundmodell,
        },
      );
      await hole();
      fehler = '';
    } catch (ursache) {
      fehler = fehlertext(ursache);
    } finally {
      bestellt = '';
    }
  }

  /**
   * Anhalten. Ein wartender Lauf geht ohne Rückfrage - an ihm ist noch nichts
   * gerechnet. Ein rechnender fragt nach: Was er bisher gerechnet hat, ist
   * danach verloren, und ein Neustart beginnt von vorn.
   */
  async function halte(lauf: Lauf) {
    if (
      lauf.status === 'laeuft' &&
      !confirm(
        `${lauf.code} anhalten?\n\nWas bisher gerechnet wurde, geht verloren. ` +
          'Der Lauf bleibt als angehalten stehen und lässt sich von vorn neu starten.',
      )
    )
      return;
    try {
      await halteAn(lauf.job_id);
      await hole();
    } catch (ursache) {
      fehler = fehlertext(ursache);
    }
  }

  /** Neu starten - derselbe Auftrag, derselbe Schnappschuss; der alte Lauf geht. */
  async function neuStarten(lauf: Lauf) {
    try {
      await starteNeu(lauf.job_id);
      await hole();
      fehler = '';
    } catch (ursache) {
      fehler = fehlertext(ursache);
    }
  }

  /** Die Rückfrage und was sie nennt: `lib/laufloeschen.ts`. */
  async function loesche(lauf: Lauf) {
    loescht = lauf.job_id;
    try {
      if (!(await loescheNachRueckfrage(lauf))) return;
      await hole();
      fehler = '';
    } catch (ursache) {
      fehler = fehlertext(ursache);
    } finally {
      loescht = '';
    }
  }

  onMount(() => {
    let uhr: ReturnType<typeof setTimeout>;
    let beendet = false;

    // Ein sich selbst neu stellender Wecker statt eines festen Intervalls: So
    // hängt der Takt am Zustand, und zwei Abfragen können sich nicht
    // überholen, wenn der Server einmal länger braucht.
    async function takt() {
      await hole();
      if (beendet) return;
      uhr = setTimeout(takt, arbeitet || wartend ? TAKT_LAEUFT : TAKT_RUHT);
    }

    takt();
    return () => {
      beendet = true;
      clearTimeout(uhr);
    };
  });
</script>

<Aufteilung />

{#if fehler}
  <p class="fehler">{fehler}</p>
{/if}

<!-- Die Läufe vor der Bestellung: Wer diese Seite öffnet, will meist wissen,
     wie weit der laufende ist, und erst danach den nächsten beauftragen.
     Fertige stehen hier nicht - sie sind Modelle und stehen in der
     Modelltafel. -->
{#if offeneLaeufe.length}
  <h2>Läufe</h2>
  <div class="laeufe">
    {#each offeneLaeufe as lauf (lauf.job_id)}
      <!-- `offen` hebt die Karte hervor, solange gerechnet wird. Ein hängender
           Lauf gehört nicht dazu: Er sagt zwar `laeuft`, aber hervorzuheben ist
           er nicht, weil dort etwas geschieht, sondern weil dort nichts mehr
           geschieht - und das sagt schon das Wort daneben. -->
      <div class="karte lauf" class:offen={lauf.status === 'laeuft' && !lauf.haengt}>
        <div class="kopfzeile">
          <p class="marke">
            <!-- Die Kennung sagt, **welcher** Stand, der Optionscode, **was**
                 er ist - beide dieselben wie in der Modelltafel. Der Code ist
                 der Weg in die Einzelansicht. -->
            {#if lauf.kennung}<code class="kennung">{lauf.kennung}</code>{/if}
            <a class="titel" href="#{LAUF_ROUTE}{lauf.job_id}">{lauf.code}</a>
          </p>
          <span class="rechts">
            <!-- Ein hängender Lauf sagt `laeuft`; nur hier widerspricht die Ansicht. -->
            <span class="zustand {lauf.haengt ? 'gescheitert' : lauf.status}">
              {lauf.haengt ? 'hängt' : (STATUS[lauf.status] ?? lauf.status)}
            </span>
            <!-- Der Papierkorb sitzt in der Kopfzeile der Karte und nicht bei
                 den Knöpfen darunter: Dort stehen die Wege weiter, hier der
                 eine Weg hinaus. Beschriftet für Vorlesestimmen, denn ein
                 Sinnbild allein sagt nichts. Nur mit Trainerschlüssel. -->
            {#if darfLoeschen()}
              <Papierkorb
                title={lauf.loeschbar
                  ? 'Diesen Lauf löschen'
                  : 'Ein rechnender Lauf lässt sich nicht löschen'}
                label="Lauf {lauf.code} löschen"
                disabled={!lauf.loeschbar || loescht === lauf.job_id}
                onclick={() => loesche(lauf)}
              />
            {/if}
          </span>
        </div>

        <!-- Nur die Zahl, auf der gelernt wird. Was wofür, steht im Steckbrief
             des Laufs. -->
        <p class="gedaempft klein">
          {zeitpunkt(lauf.erstellt)} ·
          {lauf.trainingsproben_geschaetzt ? '≈ ' : ''}{lauf.trainingsproben} Trainingsproben
          · {daten?.faltungen ?? 6} Faltungen
          {#if tempoErgebnis(lauf)} · {tempoErgebnis(lauf)}{/if}
          {#if lauf.batch} · Batch, {lauf.batch.stelle} von {lauf.batch.von}{/if}
        </p>

        {#if lauf.haengt}
          <!-- Kein Balken, sondern wie weit er kam und seit wann nichts geschah. -->
          <p class="hinweise">
            Keine Ausgabe seit {stillstand(lauf.stillstand_s)}{#if lauf.anteil !== null},
              stehen geblieben bei {(lauf.anteil * 100).toFixed(0)} %{/if}. Nicht fortsetzbar.
          </p>
        {:else if lauf.status === 'laeuft'}
          <!-- Der Balken bleibt leer, solange der Trainer die Schrittzahl nicht
               genannt hat: Ein Balken, der bei null steht und nicht weiß, wovon,
               ist eine Behauptung. Die Stufe daneben sagt, dass es vorangeht. -->
          <div class="balken" aria-hidden="true">
            <div class="fuellung" style="width: {(lauf.anteil ?? 0) * 100}%"></div>
          </div>
          <p class="klein">
            {wobei(lauf)}
            {#if lauf.anteil !== null}
              <span class="gedaempft">· {(lauf.anteil * 100).toFixed(0)} %</span>
            {/if}
          </p>
        {/if}

        {#if lauf.fehler}
          <p class="hinweise">{lauf.fehler}</p>
        {/if}

        {#if lauf.wird_angehalten}
          <p class="klein gedaempft">Wird angehalten …</p>
        {:else if lauf.status === 'wartet' || lauf.status === 'laeuft'}
          <div class="reihe">
            <button class="knopf" onclick={() => halte(lauf)}>
              {lauf.status === 'wartet' ? 'Zurücknehmen' : 'Anhalten'}
            </button>
          </div>
        {:else if lauf.neu_startbar}
          <!-- Neu starten belegt die Karte wie ein neuer Auftrag und verlangt
               deshalb denselben Schlüssel. -->
          <div class="reihe">
            <button
              class="knopf"
              onclick={() => neuStarten(lauf)}
              disabled={!darfTrainieren}
              title={darfTrainieren
                ? 'Derselbe Auftrag noch einmal; dieser Lauf wird dabei entfernt'
                : 'Erst unter „Zugangsdaten“ den Trainerschlüssel eintragen'}
            >
              Neu starten
            </button>
          </div>
        {/if}
      </div>
    {/each}
  </div>
{/if}

<h2>Training</h2>

<!-- Die Erklärung einer Option steht in ihrer Blase, sichtbar nur, was die
     Wahl sperrt. -->
{#snippet option(wahl: Wahl | Grundmodell, anteil: string, sperre = '')}
  <span use:erklaert={wahl.erklaerung}>
    <strong>{wahl.name}</strong>
    {#if wahl.code}<code class="glied">{wahl.code}</code>{/if}
    {#if anteil}<small class="anteil" title="Anteil der gezählten Modelle">{anteil}</small>{/if}
    {#if sperre}<span class="gedaempft">{sperre}</span>{/if}
  </span>
{/snippet}

<div class="karte bestellung">
  {#if daten && !daten.bereit}
    <p>{daten.hinweis}</p>
  {:else if daten}
    {#if darfTrainieren}
      <div class="arten">
        <div role="group" aria-label="Was beauftragt wird">
          <button
            type="button"
            class:aktiv={art === 'einzeln'}
            aria-pressed={art === 'einzeln'}
            onclick={() => (gewaehlteArt = 'einzeln')}>Ein Training</button
          >
          <button
            type="button"
            class:aktiv={art === 'batch'}
            aria-pressed={art === 'batch'}
            use:erklaert={`Mehrere Trainings nacheinander: die Strategie, die ${gesamt ? 'insgesamt' : 'bei dieser Stimme'} bisher am besten war, am Anfang und am Ende, dazwischen die nächstbesten.`}
            onclick={() => (gewaehlteArt = 'batch')}>Batch</button
          >
        </div>
        <label
          class="wissen"
          use:erklaert={'An: Anteile, Equalizer, Rangfolge und Batch beruhen auf allen bisherigen Trainings. Aus: nur auf denen dieser Stimme. Trainiert wird immer nur auf ihren eigenen Aufnahmen.'}
        >
          <span>Gesamtwissen</span>
          <input type="checkbox" role="switch" bind:checked={gesamtGewaehlt} />
        </label>
      </div>
    {/if}

    {#if art === 'einzeln'}
      <!-- Die Reihenfolge der Felder ist die der Glieder im Optionscode
           (`wortlaut/laeufe.optionscode`). -->
      <div class="wahlen">
        <fieldset>
          <legend use:erklaert={ACHSE.Grundmodell}>Grundmodell</legend>
          {#each daten.grundmodelle as wahl (wahl.schluessel)}
            <label class="option">
              <input
                type="radio"
                bind:group={grundmodell}
                value={wahl.schluessel === daten.basismodell ? '' : wahl.schluessel}
              />
              {@render option(wahl, prozent('Grundmodell', wahl))}
            </label>
          {/each}
        </fieldset>

        <fieldset>
          <legend use:erklaert={ACHSE.Methode}>Methode</legend>
          {#each daten.methoden as wahl (wahl.schluessel)}
            {@const geht = erlaubteMethoden.includes(wahl.schluessel)}
            <label class="option" class:nichtmoeglich={!geht}>
              <input
                type="radio"
                bind:group={methode}
                value={wahl.schluessel}
                disabled={!geht}
              />
              {@render option(
                wahl,
                prozent('Methode', wahl),
                geht ? '' : `Mit ${gewaehltesGrundmodell?.name} nicht möglich (GPU-Speicher).`,
              )}
            </label>
          {/each}
        </fieldset>

        <!-- Nur mit LoRA (`training/adapter.py`). -->
        <fieldset disabled={!mitLora}>
          <legend use:erklaert={ACHSE['LoRA-Ziele']}>LoRA-Ziele</legend>
          {#each daten.lora_ziele as wahl (wahl.schluessel)}
            {@const geht = loraGeht(wahl.schluessel, loraRang)}
            <label class="option" class:nichtmoeglich={!mitLora || !geht}>
              <input type="radio" bind:group={loraZiele} value={wahl.schluessel} disabled={!geht} />
              {@render option(
                wahl,
                prozent('LoRA-Ziele', wahl),
                geht
                  ? ''
                  : `Mit Rang ${loraRang} und ${gewaehltesGrundmodell?.name} nicht möglich (GPU-Speicher).`,
              )}
            </label>
          {/each}
        </fieldset>

        <fieldset disabled={!mitLora}>
          <legend use:erklaert={ACHSE['LoRA-Rang']}>LoRA-Rang</legend>
          {#each daten.lora_raenge as wahl (wahl.schluessel)}
            {@const geht = loraGeht(loraZiele, wahl.schluessel)}
            <label class="option" class:nichtmoeglich={!mitLora || !geht}>
              <input type="radio" bind:group={loraRang} value={wahl.schluessel} disabled={!geht} />
              {@render option(
                wahl,
                prozent('LoRA-Rang', wahl),
                geht
                  ? ''
                  : `Mit diesen Zielen und ${gewaehltesGrundmodell?.name} nicht möglich (GPU-Speicher).`,
              )}
            </label>
          {/each}
        </fieldset>

        <!-- Beim Kern ist er der ganze Korpus des Laufs: Die übrigen Aufnahmen
             sieht erst das Endmodell, in der Auswertung
             (`wortlaut/laeufe.py`, „Die Auswahl"). -->
        <fieldset>
          <legend use:erklaert={ACHSE.Auswahl}>Auswahl</legend>
          {#each daten.auswahlen as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={auswahl} value={wahl.schluessel} />
              {@render option(wahl, prozent('Auswahl', wahl))}
            </label>
          {/each}
        </fieldset>

        <!-- Nur Korrekturen aus „schreiben"; Vorlagen zählen immer 1. -->
        <fieldset>
          <legend use:erklaert={ACHSE.Korrekturen}>Korrekturen</legend>
          {#each daten.korrekturgewichte as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={korrekturgewicht} value={wahl.schluessel} />
              {@render option(wahl, prozent('Korrekturen', wahl))}
            </label>
          {/each}
        </fieldset>

        <!-- Lernt nur mit, gemessen wird es nie (`training/selbsttraining.py`). -->
        <fieldset>
          <legend use:erklaert={ACHSE.Selbsttraining}>Selbsttraining</legend>
          {#each daten.selbsttraininge as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={selbsttraining} value={wahl.schluessel} />
              {@render option(wahl, prozent('Selbsttraining', wahl))}
            </label>
          {/each}
        </fieldset>

        <fieldset>
          <legend use:erklaert={ACHSE.Epochen}>Epochen</legend>
          {#each daten.dauern as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={dauer} value={wahl.schluessel} />
              {@render option(wahl, prozent('Epochen', wahl))}
            </label>
          {/each}
        </fieldset>

        <!-- Wählt besten Checkpoint, Abbruch und α (`wortlaut/laeufe.py`,
             „Wonach ausgewählt wird"). -->
        <fieldset>
          <legend use:erklaert={ACHSE.Steuergröße}>Steuergröße</legend>
          {#each daten.steuerungen as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={steuerung} value={wahl.schluessel} />
              {@render option(wahl, prozent('Steuergröße', wahl))}
            </label>
          {/each}
        </fieldset>

        <!-- Nur im Training; ausgeliefert wird immer mit 30 Sekunden
             (`training/fenster.py`). -->
        <fieldset>
          <legend use:erklaert={ACHSE.Fenster}>Fenster</legend>
          {#each daten.fenster as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={fenster} value={wahl.schluessel} />
              {@render option(wahl, prozent('Fenster', wahl))}
            </label>
          {/each}
        </fieldset>

        <!-- Online, je Durchgang neu gewürfelt. -->
        <fieldset>
          <legend use:erklaert={ACHSE.Augmentierung}>Augmentierung</legend>
          {#each daten.augmentierungen as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={augmentierung} value={wahl.schluessel} />
              {@render option(wahl, prozent('Augmentierung', wahl))}
            </label>
          {/each}
        </fieldset>

        <fieldset>
          <legend use:erklaert={ACHSE.Tempo}>Tempo</legend>
          {#each daten.tempi as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={tempowahl} value={wahl.schluessel} />
              {@render option(wahl, prozent('Tempo', wahl))}
            </label>
          {/each}
        </fieldset>

        <fieldset>
          <legend use:erklaert={ACHSE.Abschluss}>Abschluss</legend>
          {#each daten.abschluesse as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={abschluss} value={wahl.schluessel} />
              {@render option(wahl, prozent('Abschluss', wahl))}
            </label>
          {/each}
        </fieldset>

        <!-- Wirkt nur beim Dekodieren, dort aber überall, wo der Stand hört
             (`training/kontext.py`). -->
        <fieldset>
          <legend use:erklaert={ACHSE.Kontext}>Kontext</legend>
          {#each daten.kontexte as wahl (wahl.schluessel)}
            <label class="option">
              <input type="radio" bind:group={kontext} value={wahl.schluessel} />
              {@render option(wahl, prozent('Kontext', wahl))}
            </label>
          {/each}
        </fieldset>
      </div>

      {#if !darfTrainieren}
        <!-- Ein Lauf belegt die Karte für Stunden, und das soll nicht jeder
             anstoßen können, der einen Aufnahmelink hat. -->
        <p class="hinweise">
          {lage.trainieren === 'falsch' ? 'Trainerschlüssel stimmt nicht' : 'Trainerschlüssel fehlt'}
          - <a href="#{ZUGANGSDATEN_PFAD}">Zugangsdaten</a>
        </p>
      {/if}

      <div class="reihe">
        <button
          class="knopf haupt"
          onclick={bestelle}
          disabled={bestellt === 'laeuft' || !darfTrainieren}
        >
          Training beauftragen
        </button>
        {#if gerechnetGenau.has(bestellschluessel)}
          <span class="gedaempft"
            >{gesamt ? 'Für diese Stimme schon gerechnet.' : 'Schon gerechnet.'}</span
          >
        {/if}
      </div>
    {:else if befund}
      <Batch
        {befund}
        grundmodelle={batchmodelle}
        aktuell={geholtFuer === wunsch}
        bind:folgeAnzahl
        bind:abgewaehlt
        bind:gleichOft
        beauftragt={hole}
      />
    {:else if !befundFehler}
      <p class="gedaempft">Wird geladen …</p>
    {/if}

    {#if daten.aufnahmen_neu > 0 && daten.laeufe.some((lauf) => lauf.status === 'fertig')}
      <!-- Kein Knopf, der von selbst drückt: Ein Lauf belegt die Karte und
           friert einen Stand des Korpus ein; von allein angestoßen wüsste
           hinterher niemand, welche Aufnahmen in welchem Modell stecken. -->
      <p class="neu">
        <strong>{daten.aufnahmen_neu}</strong>
        {daten.aufnahmen_neu === 1 ? 'neue Aufnahme' : 'neue Aufnahmen'} seit dem letzten fertigen
        Lauf ({daten.aufnahmen_jetzt} insgesamt).
      </p>
    {/if}

    {#if anzahlGesamt}
      <Equalizer {regler} gesamt={anzahlGesamt} />
    {/if}
    {#if befundFehler}
      <p class="fehler">{befundFehler}</p>
    {:else if befund && (befund.laeufe || art === 'batch')}
      <Rangfolge
        {befund}
        gewaehlt={art === 'batch' ? Math.min(folgeAnzahl, befund.vorgabe.folge_hoechstens) : 0}
        jeGrundmodell={abwechselnd ? batchmodelle : null}
        uebernimm={art === 'einzeln' ? uebernimm : null}
      />
    {/if}
  {:else}
    <p class="gedaempft">Wird geladen …</p>
  {/if}
</div>

<style>
  /* Der Titel ist der Weg in die Einzelansicht. Er soll aussehen wie eine
     Überschrift und sich anfassen lassen wie ein Link - unterstrichen erst
     beim Zeigen, damit die Liste nicht wie ein Linkverzeichnis aussieht. */
  .titel {
    color: inherit;
    text-decoration: none;
  }

  .titel:hover,
  .titel:focus-visible {
    text-decoration: underline;
  }

  .titel {
    font-family: ui-monospace, Menlo, Consolas, monospace;
  }

  /* Die Kurzkennung: klein, einfarbig, monospace - sie soll gefunden und
     verglichen werden, nicht gelesen. */
  .kennung {
    font-size: 0.8em;
    padding: 0.05em 0.35em;
    border: 1px solid var(--rand);
    border-radius: 3px;
    color: var(--gedaempft);
    margin-right: 0.35em;
    white-space: nowrap;
  }

  .bestellung {
    margin-bottom: 1.4rem;
  }

  .wahlen {
    display: flex;
    flex-wrap: wrap;
    gap: 1rem 2rem;
    margin-bottom: 0.8rem;
  }

  /* `min-width: 0` auch hier, und zwar gegen eine Eigenheit von `fieldset`:
     Es bringt eine eigene Mindestbreite mit, die sich an seinem Inhalt
     bemisst, und ignoriert damit als Flex-Element die Breite der Karte. */
  fieldset {
    border: none;
    padding: 0;
    margin: 0;
    min-width: 0;
    flex: 1 1 18rem;
  }

  legend {
    padding: 0;
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--gedaempft);
    margin-bottom: 0.4rem;
  }

  .option {
    display: flex;
    align-items: flex-start;
    gap: 0.6rem;
    margin: 0 0 0.5rem;
    cursor: pointer;
  }

  /* Der Knopf behält sein Maß, der Text nimmt den Rest. `min-width: 0` ist
     dabei die halbe Miete: Ohne das schrumpft ein Flex-Element nicht unter
     seinen Inhalt, und eine lange Begründung schöbe sich aus der Karte
     hinaus, statt umzubrechen. */
  .option input {
    flex: none;
    margin-top: 0.2rem;
  }

  .option > span {
    flex: 1;
    min-width: 0;
  }

  .option span {
    display: block;
    margin: 0;
  }

  .option .gedaempft {
    font-size: 0.85rem;
    line-height: 1.4;
  }

  /* Das Glied dieser Wahl im Optionscode. */
  .glied {
    margin-left: 0.35em;
    padding: 0 0.3em;
    border: 1px solid var(--akzent);
    border-radius: 3px;
    color: var(--akzent);
    font-size: 0.8em;
    white-space: nowrap;
  }

  /* Wie viele der gezählten Modelle diese Wahl haben - dieselbe Zahl, die
     der Equalizer als Balken zeigt. */
  .anteil {
    margin-left: 0.35em;
    color: var(--gedaempft);
    font-size: 0.75em;
    white-space: nowrap;
  }

  /* Nicht versteckt, sondern abgeblendet: Dass volles Training mit `medium`
     nicht geht, ist eine Auskunft. Eine Wahl, die spurlos verschwindet,
     hinterlässt die Frage, ob man sie sich eingebildet hat. */
  .option.nichtmoeglich {
    cursor: default;
    opacity: 0.55;
  }

  /* Ein Hinweis, kein Alarm: Dass Aufnahmen dazugekommen sind, ist der
     Normalfall und kein Fehler. */
  .neu {
    margin: 0.9rem 0 0;
    padding: 0.5rem 0.7rem;
    border-left: 3px solid var(--akzent);
    background: var(--akzent-hell);
    border-radius: 0 0.3rem 0.3rem 0;
    font-size: 0.9rem;
  }

  /* Zwei Wege zum selben Ziel, aussehend wie die Ansichten der Kopfleiste. */
  .arten {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem 1.5rem;
    margin-bottom: 1rem;
  }

  .arten [role='group'] {
    display: flex;
    gap: 0.3rem;
  }

  .wissen {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    margin: 0;
    cursor: pointer;
  }

  .wissen span {
    margin: 0;
  }

  .arten button {
    padding: 0.35rem 0.8rem;
    border: none;
    border-radius: 0.4rem;
    background: none;
    color: var(--akzent);
    font: inherit;
    font-size: 0.95rem;
    cursor: pointer;
  }

  .arten button:hover,
  .arten button.aktiv {
    background: var(--akzent-hell);
  }

  .arten button.aktiv {
    font-weight: 600;
  }

  .laeufe {
    display: flex;
    flex-direction: column;
    gap: 0.8rem;
  }

  .lauf.offen {
    border-color: var(--akzent);
  }

  .kopfzeile {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.4rem 1rem;
  }

  .marke {
    margin: 0;
    font-weight: 600;
    color: var(--akzent);
  }

  .rechts {
    display: inline-flex;
    align-items: center;
    gap: 0.6rem;
  }

  .zustand {
    font-size: 0.85rem;
    color: var(--gedaempft);
  }

  .zustand.gescheitert {
    color: var(--fehler);
    font-weight: 600;
  }

  .zustand.fertig {
    color: var(--akzent);
    font-weight: 600;
  }

  .klein {
    font-size: 0.85rem;
    margin: 0.3rem 0;
  }

  .balken {
    height: 0.5rem;
    margin: 0.6rem 0 0.2rem;
    border-radius: 0.25rem;
    background: var(--rand);
    overflow: hidden;
  }

  .fuellung {
    height: 100%;
    background: var(--akzent);
    transition: width 0.4s ease;
  }
</style>
