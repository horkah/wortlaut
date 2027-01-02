// Die gemeinsamen Einstellungen des Svelte-Übersetzers. Die drei Apps reichen sie
// in ihrer eigenen svelte.config.js durch; für die Dateien hier findet
// `svelte-check` sie unmittelbar.
//
// Ausgeblendet werden nur diese drei Hinweise, mit Namen: Schreibweisen, die
// Svelte 5 weiter übersetzt, aber als abgekündigt meldet, und die hier durchgehend
// vorkommen. Ungefiltert gingen zwischen ihnen die Hinweise unter, die auf einen
// Fehler zeigen. Vor einem Wechsel auf Svelte 6 müssen sie umgeschrieben sein.
const ABGEKUENDIGT = new Set([
  'class_directive_deprecated', // class:name={…}
  'action_deprecated', // use:aktion
  'const_tag_deprecated', // {@const …}
]);

export default {
  compilerOptions: {
    warningFilter: (warnung) => !ABGEKUENDIGT.has(warnung.code),
  },
};
