import { test, expect } from "@playwright/test";
import { ALLOWED_EXTERNAL_HOSTS, isAllowedExternalUrl } from "../../src/lib/external";
import {
  amendmentHref,
  convenenteHref,
  EXTERNAL_LINK_LABELS,
  isAmendmentCode,
} from "../../src/lib/labels";

// Journalism plan A4 / ADR-023 §6: deep links go only to official government hosts, over https, and are
// for humans. The backend builds the URLs (app/queries/external_links.py); this is the frontend's second
// line: the component refuses to render a link to any other host.

const PORTAL_CONVENIO = "https://portaldatransparencia.gov.br/convenios/965689";
const TRANSFEREGOV =
  "https://discricionarias.transferegov.sistema.gov.br/voluntarias/ConsultarProposta/" +
  "ResultadoDaConsultaDeConvenioSelecionarConvenio.do?sequencialConvenio=965689&Usr=guest&Pwd=guest";

test.describe("external link allow-list", () => {
  test("the two official hosts of ADR-023 §5 are allowed, nothing else is listed", () => {
    expect([...ALLOWED_EXTERNAL_HOSTS].sort()).toEqual(
      ["discricionarias.transferegov.sistema.gov.br", "portaldatransparencia.gov.br"].sort(),
    );
  });

  test("the links the backend builds pass", () => {
    expect(isAllowedExternalUrl(PORTAL_CONVENIO)).toBe(true);
    expect(isAllowedExternalUrl(TRANSFEREGOV)).toBe(true);
    expect(isAllowedExternalUrl("https://portaldatransparencia.gov.br/emendas/detalhe?codigoEmenda=202460110004")).toBe(true);
    expect(isAllowedExternalUrl("https://portaldatransparencia.gov.br/pessoa-juridica/06535751000199")).toBe(true);
  });

  test("other hosts, look-alikes, plain http, credentials in the URL and non-URLs are refused", () => {
    for (const bad of [
      "https://example.com/convenios/1",
      "https://portaldatransparencia.gov.br.evil.example/convenios/1",
      "https://evil.example/https://portaldatransparencia.gov.br/convenios/1",
      "https://www.portaldatransparencia.gov.br/convenios/1",
      "http://portaldatransparencia.gov.br/convenios/1",
      "https://user:secret@portaldatransparencia.gov.br/convenios/1",
      "//portaldatransparencia.gov.br/convenios/1",
      "javascript:alert(1)",
      "/convenios/1",
      "",
      "not a url",
    ]) {
      expect(isAllowedExternalUrl(bad), bad).toBe(false);
    }
    expect(isAllowedExternalUrl(null)).toBe(false);
    expect(isAllowedExternalUrl(undefined)).toBe(false);
  });
});

test.describe("amendment links and labels", () => {
  test("an amendment code links to its page; anything the API would refuse does not", () => {
    expect(amendmentHref("202460110004")).toBe("/emendas/202460110004");
    expect(amendmentHref("SI-0a1b2c3d")).toBe("/emendas/SI-0a1b2c3d");
    expect(amendmentHref("")).toBe("");
    expect(amendmentHref("2024601100")).toBe("");
    expect(amendmentHref("../graph")).toBe("");
    expect(isAmendmentCode("202460110004")).toBe(true);
    expect(isAmendmentCode("SI-0A1B2C3D")).toBe(false); // the API pattern is lower-case hex
    expect(isAmendmentCode("20246011000a")).toBe(false);
  });

  test("a convenente links to the supplier page of its entity id, or nowhere", () => {
    expect(convenenteHref("beneficiary_06535751000199")).toBe("/companies/06535751000199");
    expect(convenenteHref("supplier_6869")).toBe("/suppliers/6869");
    expect(convenenteHref(null)).toBe("");
    expect(convenenteHref("author_5")).toBe("");
    expect(convenenteHref("beneficiary_")).toBe("");
  });

  test("the link labels are the pt-BR copy of the plan", () => {
    expect(EXTERNAL_LINK_LABELS.portalConvenio).toBe("Ver no Portal da Transparência");
    expect(EXTERNAL_LINK_LABELS.transferegovConvenio).toBe("Ver no TransfereGov");
    expect(EXTERNAL_LINK_LABELS.portalAmendment).toBe("Ver emenda no Portal da Transparência");
  });
});
