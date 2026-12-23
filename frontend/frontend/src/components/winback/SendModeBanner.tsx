import Notice from "@/components/Notice";

/** Always on the win-back pages. dryRun comes from the last answer of the backend. */
export default function SendModeBanner({ dryRun }: { dryRun: boolean | undefined }) {
  if (dryRun === undefined) {
    return <Notice tone="info">The sending mode is not known until the server answers.</Notice>;
  }
  return dryRun ? (
    <Notice tone="info">
      <strong className="font-semibold">Test mode: no emails are sent</strong>
    </Notice>
  ) : (
    <Notice tone="warning">
      <strong className="font-semibold">Real sending is on</strong>. Approved emails really go out,
      but only to the test addresses.
    </Notice>
  );
}
