export {};

interface NfI18n {
  t(key: string, params?: Record<string, string | number>): string;
  lang?: string;
  setLang?(lang: string): void;
}

interface NovelForgeDiff {
  diffLines(
    oldStr: string,
    newStr: string
  ): Array<{ type: "equal" | "delete" | "insert"; value: string }>;
}

declare global {
  interface Window {
    NF_I18N?: NfI18n;
    NovelForgeDiff?: NovelForgeDiff;
    AutumnNote?: any;
    AutumnNoteLocale_uk?: any;
    AutumnNoteLocale_ru?: any;
  }
}
