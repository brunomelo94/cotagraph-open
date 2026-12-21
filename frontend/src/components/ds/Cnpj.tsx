import { formatCnpj } from "@/utils/format";

export function Cnpj({ value }: { value: string }) {
  return <span className="font-mono tabular-nums">{formatCnpj(value)}</span>;
}
