import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { useTemplates } from "@/hooks/use-templates";
import type { AgentDraft, DraftReply, OfferGroup } from "@/types";
import TemplateSelect from "./TemplateSelect";

interface ChangeTemplateProps {
  draft: AgentDraft;
  group: OfferGroup;
  saving: boolean;
  onChange: (reply: DraftReply) => void;
}

/** Another template for this one customer. The draft is written again, the others stay as they are. */
export default function ChangeTemplate({ draft, group, saving, onChange }: ChangeTemplateProps) {
  const { query, usable } = useTemplates();
  const [chosenId, setChosenId] = useState<number>();
  // The current one is not in the list. A run keeps its own copy, which can be older than the template.
  const others = usable.filter((t) => t.template_id !== draft.template_id);
  const chosen = others.find((t) => t.template_id === chosenId);

  return (
    <div className="mt-5 space-y-3 border-t pt-5">
      <Label htmlFor="change-template">Change template</Label>
      {query.isError ? (
        <p className="text-sm text-muted-foreground">The templates could not be loaded.</p>
      ) : query.data && others.length === 0 ? (
        <p className="text-sm text-muted-foreground">There is no other template you can use.</p>
      ) : (
        <>
          <TemplateSelect
            id="change-template"
            templates={others}
            value={chosen?.template_id}
            placeholder="Choose another template"
            disabled={saving}
            onChange={setChosenId}
          />
          {chosen && (
            <p className="text-sm">
              This customer will get <strong>{chosen.offer_texts[group]}</strong>.{" "}
              {draft.rewrites_left > 0
                ? "The AI writes the email again."
                : "The email gets the standard text, because the AI cannot write it again."}
            </p>
          )}
          <Button
            variant="outline"
            className="h-11 w-full px-5"
            disabled={saving || !chosen}
            onClick={() =>
              chosen && onChange({ action: "change_template", template_id: chosen.template_id })
            }
          >
            Use this template
          </Button>
        </>
      )}
    </div>
  );
}
