export function Footer() {
  return (
    <footer className="border-t border-rule">
      <div className="mx-auto flex max-w-6xl flex-col gap-2 px-4 py-6 text-caption sm:flex-row sm:px-6">
        <span>Projeto independente e não oficial · dados públicos</span>
        <span className="sm:ml-auto">Fontes: Câmara dos Deputados, Senado Federal, Portal da Transparência, TransfereGov, Receita Federal</span>
      </div>
    </footer>
  );
}
