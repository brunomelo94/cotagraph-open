import { BasicsGallery } from "./gallery/BasicsGallery";
import { DataGallery } from "./gallery/DataGallery";

/** Dev-only catalogue of ds components; used by gate tests and agent UX review. */
export function DsGallery() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-12 px-4 py-8">
      <h1 className="text-page-title">Galeria do design system</h1>
      <BasicsGallery />
      <DataGallery />
    </div>
  );
}
