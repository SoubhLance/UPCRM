import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Send } from "lucide-react";
import AdminOnly from "@/components/AdminOnly";
import FormattedText from "@/components/copilot/FormattedText";
import PlanCard from "@/components/copilot/PlanCard";
import PageHeader from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { sendChatMessage } from "@/lib/api/chat";
import { apiErrorMessage } from "@/lib/api/client";
import type { CopilotPlan, StartedPlan } from "@/types";

export const Route = createFileRoute("/_app/copilot")({
  component: CopilotPage,
});

const SUGGESTIONS = [
  "How many customers are at risk?",
  "Show the top 5 customers to win back",
  "Which offer templates are there?",
];

interface Message {
  id: string;
  from: "user" | "copilot" | "error";
  text: string;
  plan?: CopilotPlan | null;
  /** The run, once the plan was started. */
  runId?: string;
}

interface ChatState {
  chatId?: string;
  messages: Message[];
}

/** Kept while you visit other pages, and forgotten when you log out. */
const CHAT_KEY = ["copilot-chat"];
const NEW_CHAT: ChatState = { messages: [] };

function CopilotPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="AI copilot"
        description="Ask who is at risk, and let it prepare a plan to write to them. Nothing starts before you click Start, and nothing is sent before you approve it."
        actions={
          <Button asChild variant="outline" className="h-11 px-5">
            <Link to="/email-approval">Email approval</Link>
          </Button>
        }
      />
      <AdminOnly>
        <Chat />
      </AdminOnly>
    </div>
  );
}

function Chat() {
  const queryClient = useQueryClient();
  const { data: state = NEW_CHAT } = useQuery<ChatState>({
    queryKey: CHAT_KEY,
    queryFn: skipToken,
    initialData: NEW_CHAT,
    staleTime: Infinity,
    gcTime: Infinity,
  });
  const { chatId, messages } = state;
  const [input, setInput] = useState("");
  const listRef = useRef<HTMLDivElement>(null);
  const lastRef = useRef<HTMLDivElement>(null);

  const change = (next: (old: ChatState) => ChatState) =>
    queryClient.setQueryData<ChatState>(CHAT_KEY, (old) => next(old ?? NEW_CHAT));
  const add = (message: Omit<Message, "id">, id?: string) =>
    change((old) => ({
      chatId: id ?? old.chatId,
      messages: [...old.messages, { ...message, id: crypto.randomUUID() }],
    }));

  const chat = useMutation({
    mutationFn: (text: string) => sendChatMessage(text, chatId),
    onSuccess: ({ chat_id, text, plan }) => add({ from: "copilot", text, plan }, chat_id),
    onError: (err) =>
      add({ from: "error", text: apiErrorMessage(err, "The copilot could not answer.") }),
  });

  // Show the start of a new answer, because a plan can be higher than the box
  useEffect(() => {
    const list = listRef.current;
    if (!list) return;
    const last = lastRef.current;
    const toStart = last && !chat.isPending ? last.offsetTop - 16 : list.scrollHeight;
    list.scrollTop = toStart;
  }, [messages.length, chat.isPending]);

  const send = (text: string) => {
    const message = text.trim();
    if (!message || chat.isPending) return;
    add({ from: "user", text: message });
    setInput("");
    chat.mutate(message);
  };

  const onStarted = (id: string, { run_id, changes, new_plan }: StartedPlan) => {
    if (run_id) {
      change((old) => ({
        ...old,
        messages: old.messages.map((m) => (m.id === id ? { ...m, runId: run_id } : m)),
      }));
    } else {
      const why = changes.map((line) => `- ${line}`).join("\n");
      add({
        from: "copilot",
        text: `**Nothing was started, because something changed:**\n${why}\n\nHere is the new plan.`,
        plan: new_plan,
      });
    }
  };

  const newestPlan = messages.filter((m) => m.plan).at(-1)?.id;

  return (
    <section className="card-elevated flex h-[72dvh] min-h-96 flex-col rounded-2xl border bg-card">
      <div
        ref={listRef}
        role="log"
        aria-label="Conversation"
        tabIndex={0}
        className="relative flex-1 space-y-4 overflow-y-auto rounded-t-2xl p-4 outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset sm:p-6"
      >
        {messages.length === 0 && (
          <div className="flex h-full flex-col justify-center gap-3 sm:mx-auto sm:max-w-md">
            <h2 className="font-semibold">Try one of these</h2>
            {SUGGESTIONS.map((text) => (
              <button
                key={text}
                type="button"
                onClick={() => send(text)}
                className="min-h-11 cursor-pointer rounded-lg border bg-background px-4 py-2.5 text-left text-sm transition-colors outline-none hover:bg-secondary focus-visible:ring-2 focus-visible:ring-ring"
              >
                {text}
              </button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <div
            key={m.id}
            ref={i === messages.length - 1 ? lastRef : undefined}
            className={`flex flex-col gap-3 ${m.from === "user" ? "items-end" : "items-start"}`}
          >
            <div
              className={`max-w-full rounded-2xl px-4 py-2.5 text-sm leading-relaxed break-words sm:max-w-[70ch] ${BUBBLE[m.from]}`}
            >
              <span className="sr-only">{m.from === "user" ? "You: " : "Copilot: "}</span>
              {m.from === "copilot" ? (
                <FormattedText text={m.text} />
              ) : (
                <p className="whitespace-pre-line">
                  {m.from === "error" && (
                    <AlertTriangle
                      size={16}
                      className="mr-2 inline-block align-text-bottom"
                      aria-hidden="true"
                    />
                  )}
                  {m.text}
                </p>
              )}
            </div>
            {m.plan && (
              <PlanCard
                plan={m.plan}
                runId={m.runId}
                replaced={m.id !== newestPlan}
                onAnswer={(answer) => onStarted(m.id, answer)}
              />
            )}
          </div>
        ))}
        {chat.isPending && (
          <p className="text-sm text-muted-foreground">Thinking. This can take a minute.</p>
        )}
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(input);
        }}
        className="border-t p-4"
      >
        <div className="flex gap-2">
          <Input
            aria-label="Message to the copilot"
            placeholder="Ask a question"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            maxLength={2000}
            aria-describedby="copilot-hint"
            className="h-11 min-w-0 flex-1"
          />
          <Button type="submit" className="h-11 px-5" disabled={chat.isPending || !input.trim()}>
            <Send /> Send
          </Button>
        </div>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
          <p id="copilot-hint" className="text-xs text-muted-foreground">
            It remembers the last 10 questions. It cannot approve or send emails.
          </p>
          {messages.length > 0 && (
            <button
              type="button"
              disabled={chat.isPending}
              onClick={() => change(() => NEW_CHAT)}
              className="-my-2 min-h-11 cursor-pointer rounded-md text-xs font-medium text-primary outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
            >
              New chat
            </button>
          )}
        </div>
      </form>
    </section>
  );
}

const BUBBLE = {
  user: "bg-primary text-primary-foreground",
  copilot: "bg-secondary",
  error: "bg-destructive-soft text-destructive",
};
