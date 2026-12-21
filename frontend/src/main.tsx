import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ApiError } from "./api/client";
import "./index.css";
import { AppShell } from "./components/shell/AppShell";

const Dashboard = lazy(() => import("./pages/Dashboard").then((m) => ({ default: m.Dashboard })));
const People = lazy(() => import("./pages/People").then((m) => ({ default: m.People })));
const PersonRoute = lazy(() => import("./pages/PersonDetail").then((m) => ({ default: m.PersonRoute })));
const DeputyRoute = lazy(() => import("./pages/PersonDetail").then((m) => ({ default: m.DeputyRoute })));
const AuthorDetail = lazy(() => import("./pages/AuthorDetail").then((m) => ({ default: m.AuthorDetail })));
const AmendmentDetail = lazy(() => import("./pages/AmendmentDetail").then((m) => ({ default: m.AmendmentDetail })));
const CompaniesIndex = lazy(() => import("./pages/CompaniesIndex").then((m) => ({ default: m.CompaniesIndex })));
const CompanyDetail = lazy(() => import("./pages/CompanyDetail").then((m) => ({ default: m.CompanyDetail })));
const SupplierDetail = lazy(() => import("./pages/CompanyDetail").then((m) => ({ default: m.SupplierDetail })));
const Indicators = lazy(() => import("./pages/Indicators").then((m) => ({ default: m.Indicators })));
const GraphExplorer = lazy(() => import("./pages/GraphExplorer").then((m) => ({ default: m.GraphExplorer })));
const DsGallery = lazy(() => import("./dev/DsGallery").then((m) => ({ default: m.DsGallery })));

function RouteFallback() {
  return (
    <div
      className="mx-auto flex max-w-6xl flex-col gap-3 px-4 py-6 sm:px-6"
      role="status"
      aria-busy="true"
      aria-label="Carregando página"
    >
      <div className="h-8 w-2/3 animate-pulse rounded-md bg-rule" />
      <div className="h-24 animate-pulse rounded-md bg-rule" />
    </div>
  );
}

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60_000,
      // A 404 is a definitive answer: skip the retry so "not found" shows at once.
      retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 1,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppShell>
          <Suspense fallback={<RouteFallback />}>
            <Routes>
              <Route path="/" element={<Dashboard />} />
              {/* Parlamentares (CC-1). The deputy URLs stay valid: the list is the same page and a
                  Câmara id resolves to its person (ADR-022 §5). */}
              <Route path="/people" element={<People />} />
              <Route path="/people/:personId" element={<PersonRoute />} />
              <Route path="/deputies" element={<People />} />
              <Route path="/deputies/:camaraId" element={<DeputyRoute />} />
              <Route path="/authors/:authorId" element={<AuthorDetail />} />
              <Route path="/emendas/:code" element={<AmendmentDetail />} />
              <Route path="/companies" element={<CompaniesIndex />} />
              <Route path="/companies/:cnpj" element={<CompanyDetail />} />
              <Route path="/suppliers/:supplierId" element={<SupplierDetail />} />
              <Route path="/indicadores" element={<Indicators />} />
              <Route path="/graph" element={<GraphExplorer />} />
              <Route path="/graph/:entityId" element={<GraphExplorer />} />
              {import.meta.env.DEV && <Route path="/__ds" element={<DsGallery />} />}
            </Routes>
          </Suspense>
        </AppShell>
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>
);
