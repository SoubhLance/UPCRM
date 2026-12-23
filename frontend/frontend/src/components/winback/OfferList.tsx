import { GROUPS } from "@/lib/winback";
import type { OfferTemplate } from "@/types";

/** What each group gets, in words. */
export default function OfferList({ template }: { template: OfferTemplate }) {
  return (
    <dl className="divide-y text-sm">
      {GROUPS.map(({ group, label, meaning }) => (
        <div key={group} className="flex items-baseline justify-between gap-4 py-2.5">
          <dt>
            <span className="font-medium">{label}</span>
            <span className="block text-xs text-muted-foreground">{meaning}</span>
          </dt>
          <dd className="text-right font-medium first-letter:uppercase">
            {template.offer_texts[group]}
          </dd>
        </div>
      ))}
    </dl>
  );
}
