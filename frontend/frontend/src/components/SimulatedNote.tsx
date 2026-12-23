import Notice from "@/components/Notice";

/** On every page with campaign results. */
export default function SimulatedNote() {
  return (
    <Notice tone="info">
      <strong className="font-semibold">Simulated</strong>: campaign results are random, and no
      customer gets a message from a campaign. Only Email approval sends real emails.
    </Notice>
  );
}
