/** Das Paket bringt keine Typen mit; gebraucht wird nur diese eine Funktion. */
declare module 'hyphen/de-1996' {
  export function hyphenateSync(
    text: string,
    optionen?: { hyphenChar?: string; minWordLength?: number },
  ): string;
}
