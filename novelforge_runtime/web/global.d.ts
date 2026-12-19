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
  tokenize(line: string): string[];
  diffTokens(
    oldLine: string,
    newLine: string
  ): { ops: Array<{ type: "equal" | "delete" | "insert"; value: string }>; tokenized: boolean };
  diffRich(
    oldStr: string,
    newStr: string
  ): Array<
    | { kind: "equal"; lines: string[] }
    | {
        kind: "change";
        a: string[];
        b: string[];
        pairs: Array<{
          a: string;
          b: string;
          tokenized: boolean;
          aParts: Array<{ type: "equal" | "delete"; value: string }>;
          bParts: Array<{ type: "equal" | "insert"; value: string }>;
        }>;
      }
  >;
  MAX_MYERS_STEPS: number;
  MAX_TOKEN_STEPS: number;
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
