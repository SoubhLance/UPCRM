import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { OfferTemplate } from "@/types";

interface TemplateSelectProps {
  id: string;
  /** Without a visible label for it. */
  label?: string;
  templates: OfferTemplate[];
  /** Leave it out if nothing is chosen, then the placeholder shows. */
  value?: number;
  placeholder?: string;
  disabled?: boolean;
  onChange: (templateId: number) => void;
}

export default function TemplateSelect({
  id,
  label,
  templates,
  value,
  placeholder,
  disabled,
  onChange,
}: TemplateSelectProps) {
  return (
    <Select
      value={value === undefined ? "" : String(value)}
      disabled={disabled}
      // An empty value is not a choice, Radix can send it when the list changes
      onValueChange={(next) => next && onChange(Number(next))}
    >
      <SelectTrigger id={id} aria-label={label} className="h-11">
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {templates.map((t) => (
          <SelectItem
            key={t.template_id}
            value={String(t.template_id)}
            className="min-h-10 sm:min-h-8"
          >
            {t.name}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
