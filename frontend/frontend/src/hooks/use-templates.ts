import { useQuery } from "@tanstack/react-query";
import { getTemplates } from "@/lib/api/agent";
import { TEMPLATES_KEY } from "@/lib/winback";

/** The offer templates, and which of them a run can use now. */
export function useTemplates() {
  const query = useQuery({ queryKey: TEMPLATES_KEY, queryFn: getTemplates, retry: false });
  return { query, usable: query.data?.templates.filter((t) => !t.archived && !t.expired) ?? [] };
}
