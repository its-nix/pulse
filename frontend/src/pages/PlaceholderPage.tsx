interface PlaceholderPageProps {
  label: string;
}

/** Generic "coming soon" placeholder for tabs not yet implemented. */
export default function PlaceholderPage({ label }: PlaceholderPageProps) {
  return <div>{label} — בקרוב</div>;
}
