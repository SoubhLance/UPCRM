import { useRef, useState, type FormEvent } from "react";
import Notice from "@/components/Notice";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { saveTemplate } from "@/lib/api/agent";
import { apiErrorMessage } from "@/lib/api/client";
import { GROUPS } from "@/lib/winback";
import type { Offer, OfferGroup, OfferTemplate } from "@/types";

const TYPES: { value: Offer["type"]; label: string }[] = [
  { value: "percent", label: "Percent off" },
  { value: "free_delivery", label: "Free delivery" },
  { value: "money_off", label: "Money off" },
];

/** Text while someone types. The backend checks the numbers. */
interface OfferDraft {
  type: Offer["type"];
  percent: string;
  amount: string;
  above: string;
}

const toDraft = (offer?: Offer): OfferDraft => ({
  type: offer?.type ?? "percent",
  percent: offer?.type === "percent" ? String(offer.percent) : "",
  amount: offer?.type === "money_off" ? String(offer.amount) : "",
  above: offer && offer.type !== "percent" ? String(offer.above) : "",
});

function toOffer({ type, percent, amount, above }: OfferDraft): Offer {
  if (type === "percent") return { type, percent: Number(percent) };
  if (type === "free_delivery") return { type, above: Number(above) };
  return { type, amount: Number(amount), above: Number(above) };
}

interface TemplateDialogProps {
  /** Leave it out for a new template. */
  template?: OfferTemplate;
  maxPercent: number;
  onClose: () => void;
  onSaved: (template: OfferTemplate) => void;
}

export default function TemplateDialog({
  template,
  maxPercent,
  onClose,
  onSaved,
}: TemplateDialogProps) {
  const [name, setName] = useState(template?.name ?? "");
  const [occasion, setOccasion] = useState(template?.occasion ?? "");
  const [note, setNote] = useState(template?.theme_note ?? "");
  const [validUntil, setValidUntil] = useState(template?.valid_until ?? "");
  const [offers, setOffers] = useState<Record<OfferGroup, OfferDraft>>({
    critical: toDraft(template?.offers.critical),
    high: toDraft(template?.offers.high),
    other: toDraft(template?.offers.other),
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const busy = useRef(false);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    setError(null);
    try {
      const saved = await saveTemplate(
        {
          name,
          occasion,
          theme_note: note,
          valid_until: validUntil || null,
          offers: {
            critical: toOffer(offers.critical),
            high: toOffer(offers.high),
            other: toOffer(offers.other),
          },
        },
        template?.template_id,
      );
      onSaved(saved);
    } catch (err) {
      setError(apiErrorMessage(err, "The template could not be saved."));
    } finally {
      busy.current = false;
      setSaving(false);
    }
  };

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{template ? "Edit template" : "New template"}</DialogTitle>
          <DialogDescription>
            Runs that have already started keep the offers they began with.
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="template-name">Name</Label>
              <Input
                id="template-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                maxLength={60}
                className="h-11"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="template-occasion">Occasion</Label>
              <Input
                id="template-occasion"
                value={occasion}
                onChange={(e) => setOccasion(e.target.value)}
                required
                maxLength={60}
                placeholder="For example Christmas"
                className="h-11"
              />
            </div>
          </div>
          <div className="space-y-2">
            <Label htmlFor="template-note">Theme note for the AI</Label>
            <Textarea
              id="template-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={300}
              rows={3}
              aria-describedby="template-note-hint"
            />
            <p id="template-note-hint" className="text-sm text-muted-foreground">
              Only the mood, such as "warm and festive". The AI never gets the offers, so do not
              write them here.
            </p>
          </div>
          <fieldset className="space-y-4">
            <legend className="text-sm font-medium">
              Offers{" "}
              <span className="font-normal text-muted-foreground">(at most {maxPercent}% off)</span>
            </legend>
            {GROUPS.map(({ group, label, meaning }) => (
              <OfferFields
                key={group}
                id={`offer-${group}`}
                label={label}
                meaning={meaning}
                maxPercent={maxPercent}
                value={offers[group]}
                onChange={(value) => setOffers({ ...offers, [group]: value })}
              />
            ))}
          </fieldset>
          <div className="space-y-2">
            <Label htmlFor="template-day">
              Last valid day <span className="font-normal text-muted-foreground">(optional)</span>
            </Label>
            <Input
              id="template-day"
              type="date"
              value={validUntil}
              onChange={(e) => setValidUntil(e.target.value)}
              className="h-11 sm:w-52"
            />
          </div>
          {error && <Notice tone="error">{error}</Notice>}
          <div className="flex flex-wrap gap-3">
            <Button type="submit" className="h-11 px-5" disabled={saving}>
              {saving ? "Saving…" : "Save template"}
            </Button>
            <Button
              type="button"
              variant="outline"
              className="h-11 px-5"
              disabled={saving}
              onClick={onClose}
            >
              Back
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

interface OfferFieldsProps {
  id: string;
  label: string;
  meaning: string;
  maxPercent: number;
  value: OfferDraft;
  onChange: (value: OfferDraft) => void;
}

function OfferFields({ id, label, meaning, maxPercent, value, onChange }: OfferFieldsProps) {
  const number = (field: "percent" | "amount" | "above", text: string, unit: string) => (
    <div className="min-w-0 flex-1 space-y-1.5">
      <Label htmlFor={`${id}-${field}`} className="text-xs text-muted-foreground">
        {text} ({unit})
      </Label>
      <Input
        id={`${id}-${field}`}
        type="number"
        inputMode="numeric"
        min={1}
        max={field === "percent" ? maxPercent : undefined}
        step={1}
        required
        value={value[field]}
        onChange={(e) => onChange({ ...value, [field]: e.target.value })}
        className="h-11"
      />
    </div>
  );
  return (
    <div role="group" aria-label={`Offer for ${label}`} className="rounded-xl border p-3">
      <p className="mb-2.5 text-sm">
        <span className="font-medium">{label}</span>{" "}
        <span className="text-muted-foreground">{meaning}</span>
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Select
          value={value.type}
          onValueChange={(type) => onChange({ ...value, type: type as Offer["type"] })}
        >
          <SelectTrigger aria-label={`Kind of offer for ${label}`} className="h-11 w-full sm:w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {TYPES.map((type) => (
              <SelectItem key={type.value} value={type.value} className="min-h-10 sm:min-h-8">
                {type.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {value.type === "percent" && number("percent", "Off", "%")}
        {value.type === "money_off" && number("amount", "Off", "$")}
        {value.type !== "percent" && number("above", "Orders above", "$")}
      </div>
    </div>
  );
}
