import { test, expect } from "@playwright/test";
import {
  amendmentTypeLabel,
  authorKindLabel,
  beneficiaryHref,
  crossHouseLabel,
  graphNodeHref,
  payerHref,
  personHref,
  roleLabel,
  searchItemHref,
  supplierHref,
} from "../../src/lib/labels";
import { isValidId, MAX_ID } from "../../src/lib/ids";
import { formatIsoDate } from "../../src/utils/format";

test.describe("domain labels", () => {
  test("a role is never mislabelled: senator ≠ deputy, unknown is just Parlamentar", () => {
    expect(roleLabel("senator")).toBe("Senador(a)");
    expect(roleLabel("deputy")).toBe("Deputado(a) federal");
    expect(roleLabel(undefined)).toBe("Parlamentar");
    expect(roleLabel(null)).toBe("Parlamentar");
  });

  test("cross-house people are called out, single-house people are not", () => {
    expect(crossHouseLabel(["camara", "senado"])).toBe("Câmara e Senado");
    expect(crossHouseLabel(["senado"])).toBe("");
    expect(crossHouseLabel(undefined)).toBe("");
  });

  test("an unresolved author is named as such and not as a person", () => {
    expect(authorKindLabel("person_unresolved")).toBe("Autor pendente de identificação");
    expect(authorKindLabel("bancada")).toBe("Bancada estadual");
    expect(authorKindLabel("comissao")).toBe("Comissão");
    expect(authorKindLabel("relator")).toBe("Relator-geral");
    expect(authorKindLabel("something-new")).toBe("Autor de emendas");
  });

  test("every amendment type has a label; an unknown slug is shown as is", () => {
    for (const t of ["finalidade_definida", "transferencia_especial", "bancada", "comissao", "relator"]) {
      expect(amendmentTypeLabel(t)).not.toBe(t);
    }
    expect(amendmentTypeLabel("novo_tipo")).toBe("novo_tipo");
    expect(amendmentTypeLabel(null)).toBe("—");
  });
});

test.describe("canonical links", () => {
  test("a person links by person id under v2 and by Câmara id under legacy", () => {
    expect(personHref({ person_id: 7, camara_id: 69871 })).toBe("/people/7");
    expect(personHref({ camara_id: 69871 })).toBe("/deputies/69871");
    expect(personHref({ person_id: null, camara_id: null })).toBe("");
  });

  test("search results lead to the page of their own type", () => {
    expect(searchItemHref({ type: "person", id: "7" })).toBe("/people/7");
    expect(searchItemHref({ type: "deputy", id: "69871" })).toBe("/deputies/69871");
    expect(searchItemHref({ type: "author", id: "5" })).toBe("/authors/5");
    expect(searchItemHref({ type: "company", id: "07319323000191" })).toBe("/companies/07319323000191");
    expect(searchItemHref({ type: "supplier", id: "6869" })).toBe("/suppliers/6869");
  });

  test("payers: people and authors have pages, a quota holder label does not", () => {
    expect(payerHref({ payer_type: "person", person_id: 3 })).toBe("/people/3");
    expect(payerHref({ payer_type: "author", author_id: 9 })).toBe("/authors/9");
    expect(payerHref({ payer_type: "holder" })).toBe("");
    expect(payerHref({ camara_id: 5 })).toBe("/deputies/5");
  });

  test("suppliers: CNPJ page first; aggregates of individuals and unidentified suppliers get none", () => {
    expect(supplierHref({ cnpj: "07319323000191", supplier_id: 1 })).toBe("/companies/07319323000191");
    expect(supplierHref({ cnpj: null, supplier_id: 6869, kind: "airline_no_cnpj" })).toBe("/suppliers/6869");
    expect(supplierHref({ cnpj: null, supplier_id: 2, kind: "individual_aggregate" })).toBe("");
    expect(supplierHref({ cnpj: null, supplier_id: 3, kind: "unidentified" })).toBe("");
    expect(beneficiaryHref({ beneficiary_cnpj: null, supplier_id: 4, beneficiary_kind: "individual_aggregate" })).toBe("");
    expect(beneficiaryHref({ beneficiary_cnpj: null, supplier_id: 6869, beneficiary_kind: "airline_no_cnpj" })).toBe("/suppliers/6869");
  });

  test("graph nodes: each type opens its own profile", () => {
    expect(graphNodeHref({ id: "person_7", type: "person", person_id: 7 })).toBe("/people/7");
    expect(graphNodeHref({ id: "author_1009", type: "collective_author", author_id: 1009 })).toBe("/authors/1009");
    expect(graphNodeHref({ id: "deputy_5", type: "deputy", camara_id: 5 })).toBe("/deputies/5");
    expect(graphNodeHref({ id: "beneficiary_07319323000191", type: "beneficiary", cnpj_cpf: "07319323000191" })).toBe("/companies/07319323000191");
    expect(graphNodeHref({ id: "supplier_6869", type: "beneficiary", cnpj_cpf: null, supplier_id: 6869 })).toBe("/suppliers/6869");
  });
});

test.describe("ids and dates", () => {
  test("ids outside int32 are not valid (the API answers 422 there)", () => {
    expect(isValidId(1)).toBe(true);
    expect(isValidId(MAX_ID)).toBe(true);
    expect(isValidId(MAX_ID + 1)).toBe(false);
    expect(isValidId(0)).toBe(false);
    expect(isValidId(-3)).toBe(false);
    expect(isValidId(Number.NaN)).toBe(false);
  });

  test("ISO dates are formatted without a timezone shift", () => {
    expect(formatIsoDate("2026-02-01")).toBe("01/02/2026");
    expect(formatIsoDate(null)).toBe("—");
  });
});
