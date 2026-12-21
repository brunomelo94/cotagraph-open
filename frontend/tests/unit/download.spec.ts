import { test, expect } from "@playwright/test";
import {
  CSV_BLOB_TYPE,
  GENERATING_MESSAGE,
  IDLE,
  doneMessage,
  errorMessage,
  filenameFromDisposition,
  rowsFromHeader,
  typedBlob,
} from "../../src/lib/download";

// The messages of the download button (CSV fix plan, item H) and what the server says about the file.

test.describe("download messages", () => {
  test("the states say, in Portuguese, what is happening", () => {
    expect(IDLE).toEqual({ status: "idle", message: "" });
    expect(GENERATING_MESSAGE).toBe("Gerando arquivo…");
    expect(doneMessage(12426).replace(/ /g, " ")).toBe("Arquivo baixado: 12.426 linhas.");
    expect(doneMessage(1)).toBe("Arquivo baixado: 1 linha.");
    expect(doneMessage(0)).toBe("Arquivo baixado: 0 linhas.");
    expect(doneMessage(null)).toBe("Arquivo baixado.");
  });

  test("an error says whether to revisit the filters or to retry later, and never shows the raw response", () => {
    expect(errorMessage(422)).toContain("Revise os filtros");
    expect(errorMessage(404)).toContain("Revise os filtros");
    for (const status of [500, 502, 503, null]) {
      const message = errorMessage(status);
      expect(message).toContain("Não foi possível gerar o arquivo");
      expect(message).toContain("tente novamente");
      expect(message).not.toMatch(/\d{3}|detail|Internal/);
    }
  });
});

test.describe("what the server says about the file", () => {
  test("the file name comes from Content-Disposition, quoted or not", () => {
    expect(filenameFromDisposition('attachment; filename="cotagraph_recorrencia_empresas_2025_2026-11-11.csv"')).toBe(
      "cotagraph_recorrencia_empresas_2025_2026-11-11.csv",
    );
    expect(filenameFromDisposition("attachment; filename=lista.csv; size=3")).toBe("lista.csv");
    expect(filenameFromDisposition("attachment")).toBeNull();
    expect(filenameFromDisposition(null)).toBeNull();
  });

  test("the row count is a plain number or nothing", () => {
    expect(rowsFromHeader("12426")).toBe(12426);
    expect(rowsFromHeader("0")).toBe(0);
    expect(rowsFromHeader("12,5")).toBeNull();
    expect(rowsFromHeader("")).toBeNull();
    expect(rowsFromHeader(null)).toBeNull();
  });
});

test.describe("the saved blob", () => {
  test("a CSV is typed text/csv;charset=utf-8 explicitly and its bytes, BOM included, are untouched", async () => {
    const bytes = new TextEncoder().encode("\ufeffCâmara;Período\r\n");
    for (const sent of ["", "text/csv", "application/octet-stream", "text/csv; charset=utf-8"]) {
      const saved = typedBlob(new Blob([bytes], { type: sent }), "cotagraph_recorrencia_2026-11-11.CSV");
      expect(saved.type).toBe(CSV_BLOB_TYPE);
      expect(new Uint8Array(await saved.arrayBuffer())).toEqual(bytes);
      expect(new Uint8Array(await saved.arrayBuffer()).slice(0, 3)).toEqual(new Uint8Array([0xef, 0xbb, 0xbf]));
    }
    expect(CSV_BLOB_TYPE).toBe("text/csv;charset=utf-8");
  });

  test("any other file keeps the type the server sent", () => {
    const xlsx = new Blob(["PK"], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
    expect(typedBlob(xlsx, "cotagraph_recorrencia_2026-11-11.xlsx")).toBe(xlsx);
    const text = new Blob(["x"], { type: "text/plain; charset=utf-8" });
    expect(typedBlob(text, "cotagraph_LEIA-ME.txt")).toBe(text);
  });
});
