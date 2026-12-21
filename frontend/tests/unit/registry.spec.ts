import { test, expect } from "@playwright/test";
import { findForbiddenTerms } from "../../src/lib/indicators";
import {
  PARTNER_DOCUMENT_NOTE,
  PARTNER_EMPTY_STATE,
  partnerKindLabel,
  REGISTRY_COPY,
  registrationStatusTone,
} from "../../src/lib/labels";
import { formatCapital, formatPartnerDocument, formatSnapshot } from "../../src/utils/format";

// Journalism plan B2 / ADR-028 §6: a natural person's document is shown exactly as the Receita Federal
// publishes it (masked), never completed; the page says so and names the release month.

test.describe("partner document formatter", () => {
  test("a natural person's mask is formatted for reading and never completed", () => {
    expect(formatPartnerDocument("natural_person", "***123456**")).toBe("***.123.456-**");
    expect(formatPartnerDocument("foreign", "***000000**")).toBe("***.000.000-**");
  });

  test("a legal entity shows its CNPJ, or the 8-digit root the Receita publishes", () => {
    expect(formatPartnerDocument("legal_entity", "06535751000199")).toBe("06.535.751/0001-99");
    expect(formatPartnerDocument("legal_entity", "06535751")).toBe("06.535.751");
  });

  test("a missing document is null, and anything that is not the mask is refused rather than shown", () => {
    expect(formatPartnerDocument("natural_person", null)).toBeNull();
    expect(formatPartnerDocument("natural_person", "")).toBeNull();
    // Defence in depth: the API never sends these, but a full CPF must never reach the screen.
    expect(formatPartnerDocument("natural_person", "12345678901")).toBeNull();
    expect(formatPartnerDocument("natural_person", "123.456.789-01")).toBeNull();
    expect(formatPartnerDocument("foreign", "***12345**")).toBeNull();
  });
});

test.describe("registry labels and formats", () => {
  test("partner kinds have pt-BR labels; an unknown kind is neutral", () => {
    expect(partnerKindLabel("natural_person")).toBe("Pessoa física");
    expect(partnerKindLabel("legal_entity")).toBe("Pessoa jurídica");
    expect(partnerKindLabel("foreign")).toBe("Sócio estrangeiro");
    expect(partnerKindLabel("novo")).toBe("Sócio");
  });

  test("the document note says it is the registry's own published form and what the mask means", () => {
    expect(PARTNER_DOCUMENT_NOTE("2026-10")).toBe(
      "CPF parcialmente ocultado pela Receita Federal; dados do cadastro público, na forma publicada pelo próprio " +
        "cadastro. Snapshot 10/2026.",
    );
    expect(PARTNER_DOCUMENT_NOTE(null)).toContain("CPF parcialmente ocultado pela Receita Federal");
    expect(PARTNER_DOCUMENT_NOTE(null)).not.toContain("snapshot");
  });

  test("snapshot and share capital formats", () => {
    expect(formatSnapshot("2026-10")).toBe("10/2026");
    expect(formatSnapshot("TEST-2099-10")).toBe("TEST-2099-10");
    expect(formatCapital(150000.5)).toBe("R$ 150.000,50");
    expect(formatCapital(0)).toBe("R$ 0,00");
  });

  test("registration status tone: only active is positive, the rest are neutral or warning", () => {
    expect(registrationStatusTone("Ativa")).toBe("success");
    expect(registrationStatusTone("Baixada")).toBe("warning");
    expect(registrationStatusTone("Inapta")).toBe("warning");
    expect(registrationStatusTone("Suspensa")).toBe("warning");
    expect(registrationStatusTone(null)).toBe("neutral");
  });

  test("the registry copy never uses an accusatory term, and the partner list never implies ownership", () => {
    const copy = [PARTNER_DOCUMENT_NOTE("2026-10"), PARTNER_EMPTY_STATE, ...Object.values(REGISTRY_COPY)].join(" ");
    expect(findForbiddenTerms(copy)).toEqual([]);
    expect(copy.toLowerCase()).not.toContain("dono");
    expect(copy.toLowerCase()).not.toContain("proprietário");
  });
});
