import { test, expect } from "@playwright/test";
import {
  deriveAmendmentYears,
  buildAmendmentChartData,
  getLatestAmendmentYear,
} from "../../src/constants/years";
import { YearSelect } from "../../src/components/ds/YearSelect";

test.describe("amendment years and dropdown", () => {
  test("derives distinct sorted years including 2025 from amendment items", () => {
    const items = [
      { year: 2023, amount_brl: 10000 },
      { year: 2025, amount_brl: 50000 },
      { year: 2024, amount_brl: 20000 },
      { year: 2025, amount_brl: 30000 },
    ];
    const years = deriveAmendmentYears(items);
    expect(years).toEqual([2023, 2024, 2025]);
    expect(years).toContain(2025);
  });

  test("derives 2025 when 2025 is the only year with amendments", () => {
    const items = [{ year: 2025, amount_brl: 100000 }];
    const years = deriveAmendmentYears(items);
    expect(years).toEqual([2025]);
  });

  test("filters out invalid, null, or non-positive years", () => {
    const items = [
      { year: null },
      { year: undefined },
      { year: 0 },
      { year: -1 },
      { year: 2025, amount_brl: 1000 },
    ];
    const years = deriveAmendmentYears(items as any);
    expect(years).toEqual([2025]);
  });

  test("returns empty array when there are no amendment items", () => {
    expect(deriveAmendmentYears([])).toEqual([]);
  });

  test("builds chart data and yields 2025 as the latest year with amendments", () => {
    const items = [
      { year: 2023, amount_brl: 50000 },
      { year: 2024, amount_brl: 75000 },
      { year: 2025, amount_brl: 120000 },
    ];
    const years = deriveAmendmentYears(items);
    const chartData = buildAmendmentChartData(items, years);

    expect(chartData).toEqual([
      { year: 2023, total: 50000 },
      { year: 2024, total: 75000 },
      { year: 2025, total: 120000 },
    ]);

    const latestYear = getLatestAmendmentYear(chartData);
    expect(latestYear).toBe(2025);
  });

  test("yields undefined as latest year when all amounts are 0 or empty", () => {
    const items = [{ year: 2025, amount_brl: 0 }];
    const years = deriveAmendmentYears(items);
    const chartData = buildAmendmentChartData(items, years);
    expect(getLatestAmendmentYear(chartData)).toBeUndefined();
    expect(getLatestAmendmentYear([])).toBeUndefined();
  });

  test("proves 2025 data yields 2025 in the YearSelect dropdown and default Todos os anos", () => {
    const items = [
      { year: 2024, amount_brl: 50000 },
      { year: 2025, amount_brl: 100000 },
    ];
    const years = deriveAmendmentYears(items);

    // Default selection: value is undefined -> 'all' ("Todos os anos")
    const element = YearSelect({
      label: "Ano das emendas",
      years,
      value: undefined,
      onChange: () => {},
    }) as any;

    expect(element.props.value).toBe("all");

    const selectContent = element.props.children[1];
    const [allItem, yearItems] = selectContent.props.children;

    // First option is "Todos os anos"
    expect(allItem.props.value).toBe("all");
    expect(allItem.props.children).toBe("Todos os anos");

    // Year options contain 2024 and 2025
    const renderedYearOptions = yearItems.map((item: any) => ({
      value: item.props.value,
      label: item.props.children,
    }));
    expect(renderedYearOptions).toEqual([
      { value: "2024", label: 2024 },
      { value: "2025", label: 2025 },
    ]);

    // When 2025 is selected: value is "2025"
    const selectedElement = YearSelect({
      label: "Ano das emendas",
      years,
      value: 2025,
      onChange: () => {},
    }) as any;
    expect(selectedElement.props.value).toBe("2025");
  });
});
