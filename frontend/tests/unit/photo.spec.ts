import { test, expect } from "@playwright/test";
import { initialsOf, officialPhotoSrc } from "../../src/lib/photo";

test.describe("official photo helpers", () => {
  test("initials: first and last significant word, particles skipped, accents kept", () => {
    expect(initialsOf("Acácio Favacho")).toBe("AF");
    expect(initialsOf("Maria do Rosário")).toBe("MR");
    expect(initialsOf("Zé de Abreu e Silva")).toBe("ZS");
    expect(initialsOf("Bacelar")).toBe("B");
    expect(initialsOf("álvaro dias")).toBe("ÁD");
    expect(initialsOf("  ")).toBe("?");
    expect(initialsOf("")).toBe("?");
  });

  test("only an https URL on an official .leg.br host is ever rendered", () => {
    const camara = "https://www.camara.leg.br/internet/deputado/bandep/204379.jpg";
    expect(officialPhotoSrc(camara)).toBe(camara);
    expect(officialPhotoSrc("https://legis.senado.leg.br/senadores/fotos-oficiais/5672")).not.toBeNull();
    for (const bad of [
      null,
      undefined,
      "",
      42,
      "http://www.camara.leg.br/x.jpg",
      "https://example.com/x.jpg",
      "https://camara.leg.br.evil.example/x.jpg",
      "javascript:alert(1)",
      "data:image/png;base64,AAAA",
      "not a url",
      `https://www.camara.leg.br/${"a".repeat(600)}`,
    ]) {
      expect(officialPhotoSrc(bad), String(bad)).toBeNull();
    }
  });
});
