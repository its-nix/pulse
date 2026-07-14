import nixWordmark from "../assets/nix-wordmark.png";

/**
 * Slim, dependency-free brand strip: "נבנה על ידי [NIX]" on a dark surface.
 * Rendered under the authenticated shell content and at the bottom of the login screen.
 */
export default function BrandFooter() {
  return (
    <footer className="flex w-full items-center justify-center gap-2 bg-slate-900 py-3 text-xs text-slate-300">
      <span>נבנה על ידי</span>
      <img src={nixWordmark} alt="NIX" className="h-4 w-auto opacity-90" />
    </footer>
  );
}
