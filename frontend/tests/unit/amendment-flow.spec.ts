import { test, expect } from "@playwright/test";
import type { AmendmentDetail } from "../../src/api/types";
import {
  PAYMENT_INTERMEDIARY_CNPJ,
  buildAmendmentFlow,
  classifyBeneficiaryRole,
} from "../../src/lib/amendmentFlow";
import { findForbiddenTerms } from "../../src/lib/indicators";

function baseAmendment(overrides: Partial<AmendmentDetail> = {}): AmendmentDetail {
  return {
    code: "202460110004",
    synthetic_code: false,
    year: 2024,
    type: "finalidade_definida",
    amendment_type: "Emenda Individual - Transferências com Finalidade Definida",
    number: "0004",
    function: "Saúde",
    subfunction: "Assistência Hospitalar",
    locality: "PI",
    author: {
      author_id: 10,
      entity_id: "person_10",
      kind: "deputy",
      name: "Maria Silva",
      person_id: 10,
      person_entity_id: "person_10",
      pending_identification: false,
    },
    totals: {
      total_brl: 1_500_000,
      payment_count: 3,
      first_month: "2024-05-01",
      last_month: "2024-08-01",
      by_year: [{ year: 2024, total_brl: 1_500_000, payment_count: 3 }],
    },
    beneficiaries: [
      {
        supplier_id: 1,
        entity_id: "beneficiary_06535751000199",
        name: "DER-PI",
        cnpj: "06535751000199",
        kind: "public_entity",
        total_brl: 1_000_000,
        payment_count: 2,
        links: { portal: null },
      },
      {
        supplier_id: 2,
        entity_id: `beneficiary_${PAYMENT_INTERMEDIARY_CNPJ}`,
        name: "BANCO DO BRASIL SA",
        cnpj: PAYMENT_INTERMEDIARY_CNPJ,
        kind: "public_entity",
        total_brl: 500_000,
        payment_count: 1,
        links: { portal: null },
      },
    ],
    convenios: [
      {
        convenio_number: "965689",
        convenente_name: "DER-PI",
        convenente_entity_id: "beneficiary_06535751000199",
        object_description: "3ª etapa pavimentação",
        published_date: "2024-06-01",
        value_brl: 55_300_000,
        type: "finalidade_definida",
        links: { portal: null, transferegov: null },
      },
      {
        convenio_number: "952631",
        convenente_name: "SECRETARIA DE INFRAESTRUTURA",
        convenente_entity_id: null,
        object_description: "Obra complementar",
        published_date: "2024-07-01",
        value_brl: 12_000_000,
        type: "finalidade_definida",
        links: { portal: null, transferegov: null },
      },
    ],
    links: { portal_amendment: null },
    ...overrides,
  };
}

test.describe("amendment money trail Sankey layout", () => {
  test("flags payment intermediaries (Banco do Brasil) and individual aggregates separately from recipients", () => {
    expect(classifyBeneficiaryRole({ cnpj: PAYMENT_INTERMEDIARY_CNPJ, kind: "public_entity" })).toBe("intermediary");
    expect(classifyBeneficiaryRole({ cnpj: null, kind: "individual_aggregate" })).toBe("aggregate");
    expect(classifyBeneficiaryRole({ cnpj: null, kind: "unidentified" })).toBe("unidentified");
    expect(classifyBeneficiaryRole({ cnpj: "06535751000199", kind: "public_entity" })).toBe("recipient");
  });

  test("builds 3-column flow and never adds convenio valor pactuado into payment totals", () => {
    const flow = buildAmendmentFlow(baseAmendment());
    expect(flow.hasPayments).toBe(true);
    expect(flow.totalPositiveBrl).toBe(1_500_000);

    const authorNode = flow.nodes.find((n) => n.column === 0);
    expect(authorNode).toBeDefined();
    expect(authorNode!.valueBrl).toBe(1_500_000);
    expect(authorNode!.href).toBe("/people/10");

    const bbNode = flow.nodes.find((n) => n.column === 1 && n.cnpj === PAYMENT_INTERMEDIARY_CNPJ);
    expect(bbNode).toBeDefined();
    expect(bbNode!.role).toBe("intermediary");
    expect(bbNode!.badge).toBe("Intermediário de pagamento");

    // Linked convenio exists in col 2, marked as agreement value, and did NOT inflate DER-PI's payment node height.
    const derNode = flow.nodes.find((n) => n.column === 1 && n.cnpj === "06535751000199")!;
    const convNode = flow.nodes.find((n) => n.column === 2 && n.convenioNumber === "965689")!;
    expect(convNode).toBeDefined();
    expect(convNode.isAgreementValue).toBe(true);
    expect(convNode.valueBrl).toBe(55_300_000);
    expect(derNode.y1 - derNode.y0).toBeGreaterThan(bbNode!.y1 - bbNode!.y0);

    // Unlinked convenio (convenente_entity_id === null) has no fabricated ribbon.
    expect(flow.links.some((l) => l.targetId.includes("952631"))).toBe(false);
    expect(flow.unlinkedConvenios.map((c) => c.convenio_number)).toEqual(["952631"]);
  });

  test("groups large beneficiary and convenio lists without summing agreement values", () => {
    const manyBeneficiaries = Array.from({ length: 12 }, (_, i) => ({
      supplier_id: i + 1,
      entity_id: `beneficiary_${String(10000000000000 + i)}`,
      name: `Beneficiário ${i + 1}`,
      cnpj: String(10000000000000 + i),
      kind: "company",
      total_brl: (12 - i) * 100_000,
      payment_count: 1,
      links: { portal: null },
    }));
    const manyConvenios = Array.from({ length: 12 }, (_, i) => ({
      convenio_number: String(900000 + i),
      convenente_name: `Beneficiário ${i + 1}`,
      convenente_entity_id: `beneficiary_${String(10000000000000 + i)}`,
      object_description: `Objeto ${i + 1}`,
      published_date: "2024-06-01",
      value_brl: 5_000_000,
      type: "finalidade_definida" as const,
      links: { portal: null, transferegov: null },
    }));

    const flow = buildAmendmentFlow(
      baseAmendment({
        beneficiaries: manyBeneficiaries,
        convenios: manyConvenios,
      }),
    );

    const col1 = flow.nodes.filter((n) => n.column === 1);
    const col2 = flow.nodes.filter((n) => n.column === 2);
    expect(col1.length).toBeLessThanOrEqual(8);
    expect(col1.some((n) => n.role === "others")).toBe(true);
    expect(flow.hiddenBeneficiaryCount).toBe(5);
    expect(col2.length).toBeLessThanOrEqual(8);
    expect(flow.hiddenConvenioCount).toBe(4);
    expect(flow.nodes.some((n) => n.label.includes("Outros") && n.isAgreementValue && n.valueBrl > 0)).toBe(false);
  });

  test("handles non-positive beneficiary balances (estornos) cleanly without crashing", () => {
    const flow = buildAmendmentFlow(
      baseAmendment({
        beneficiaries: [
          {
            supplier_id: 1,
            entity_id: "beneficiary_06535751000199",
            name: "DER-PI",
            cnpj: "06535751000199",
            kind: "public_entity",
            total_brl: 500_000,
            payment_count: 2,
            links: { portal: null },
          },
          {
            supplier_id: 2,
            entity_id: "beneficiary_11111111000111",
            name: "ESTORNO SA",
            cnpj: "11111111000111",
            kind: "company",
            total_brl: -25_000,
            payment_count: 1,
            links: { portal: null },
          },
        ],
        convenios: [],
      }),
    );

    expect(flow.hasPayments).toBe(true);
    expect(flow.nonPositiveCount).toBe(1);
    expect(flow.totalPositiveBrl).toBe(500_000);
    expect(flow.nodes.filter((n) => n.column === 1)).toHaveLength(1);
    expect(flow.links.every((l) => l.path.startsWith("M"))).toBe(true);
  });

  test("handles pending-identification authors and uses strictly neutral Portuguese labels", () => {
    const flow = buildAmendmentFlow(
      baseAmendment({
        author: {
          author_id: 99,
          entity_id: "author_99",
          kind: "person_unresolved",
          name: "NOME NA FONTE",
          person_id: null,
          person_entity_id: null,
          pending_identification: true,
        },
      }),
    );

    const author = flow.nodes.find((n) => n.column === 0)!;
    expect(author.label).toBe("Autor pendente de identificação");
    expect(author.href).toBe("/authors/99");

    const allLabels = [
      ...flow.nodes.flatMap((n) => [n.label, n.sublabel ?? "", n.badge ?? ""]),
      ...flow.mobileBeneficiaries.flatMap((b) => [b.name, b.badge ?? ""]),
      ...flow.mobileConvenios.flatMap((c) => [c.convenioNumber, c.convenenteName, c.objectDescription ?? ""]),
    ].join(" ");
    expect(findForbiddenTerms(allLabels)).toEqual([]);
  });

  test("handles zero positive payments with convenios without summing agreement values", () => {
    const flow = buildAmendmentFlow(
      baseAmendment({
        beneficiaries: [],
        totals: {
          total_brl: 0,
          payment_count: 0,
          first_month: null,
          last_month: null,
          by_year: [],
        },
      }),
    );

    expect(flow.hasPayments).toBe(false);
    expect(flow.totalPositiveBrl).toBe(0);
    expect(flow.nodes).toHaveLength(0);
    expect(flow.mobileBeneficiaries).toHaveLength(0);
    expect(flow.mobileConvenios.length).toBeGreaterThan(0);
    expect(flow.mobileConvenios.every((c) => c.valueBrl > 0)).toBe(true);
    expect(flow.totalPositiveBrl).toBe(0);
  });
});
