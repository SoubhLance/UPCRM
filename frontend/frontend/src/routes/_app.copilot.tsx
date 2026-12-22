import { createFileRoute, Link } from "@tanstack/react-router";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Send } from "lucide-react";
import AdminOnly from "@/components/AdminOnly";
import PageHeader from "@/components/PageHeader";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { sendChatMessage } from "@/lib/api/chat";
import { apiErrorMessage } from "@/lib/api/client";

export const Route = createFileRoute("/_app/copilot")({
  component: CopilotPage,
});

const SUGGESTIONS = [
  "How many customers are inactive?",
  "Draft an email with 10% off for inactive customers",
  "Draft a thank-you message for loyal customers",
];

interface Message {
  id: string;
  from: "user" | "copilot" | "error";
  text: string;
}

function CopilotPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="AI copilot"
        description="Ask about your customers, or describe a campaign and get a draft. Nothing is sent until you launch the draft."
        actions={
          <Button asChild variant="outline" className="h-11 px-5">
            <Link to="/campaigns">See drafts</Link>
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
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const listRef = useRef<HTMLDivElement>(null);

  const add = (from: Message["from"], text: string) =>
    setMessages((all) => [...all, { id: crypto.randomUUID(), from, text }]);

  const chat = useMutation({
    mutationFn: sendChatMessage,
    onSuccess: (data) => add("copilot", data.response),
    onError: (err) => add("error", apiErrorMessage(err, "The copilot could not answer.")),
    // The copilot may have saved a draft
    onSettled: () => queryClient.invalidateQueries({ queryKey: ["campaigns"] }),
  });

  useEffect(() => {
    const list = listRef.current;
    if (list) list.scrollTop = list.scrollHeight;
  }, [messages, chat.isPending]);

  const send = (text: string) => {
    const message = text.trim();
    if (!message || chat.isPending) return;
    add("user", message);
    setInput("");
    chat.mutate(message);
  };

  return (
    <section className="card-elevated flex h-[65dvh] min-h-96 flex-col rounded-2xl border bg-card">
      <div
        ref={listRef}
        role="log"
        aria-label="Conversation"
        tabIndex={0}
        className="flex-1 space-y-4 overflow-y-auto rounded-t-2xl p-5 outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset sm:p-6"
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
        {messages.map((m) => (
          <div key={m.id} className={m.from === "user" ? "flex justify-end" : "flex"}>
            <p
              className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed break-words whitespace-pre-line sm:max-w-[70ch] ${BUBBLE[m.from]}`}
            >
              {m.from === "error" && (
                <AlertTriangle
                  size={16}
                  className="mr-2 inline-block align-text-bottom"
                  aria-hidden="true"
                />
              )}
              <span className="sr-only">{m.from === "user" ? "You: " : "Copilot: "}</span>
              {m.text}
            </p>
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
            placeholder="Ask a question or describe a campaign"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            maxLength={2000}
            aria-describedby="copilot-hint"
            className="h-11 flex-1"
          />
          <Button type="submit" className="h-11 px-5" disabled={chat.isPending || !input.trim()}>
            <Send /> Send
          </Button>
        </div>
        <p id="copilot-hint" className="mt-2 text-xs text-muted-foreground">
          The copilot does not remember earlier messages, so put everything in one message.
        </p>
      </form>
    </section>
  );
}

const BUBBLE = {
  user: "bg-primary text-primary-foreground",
  copilot: "bg-secondary",
  error: "bg-destructive-soft text-destructive",
};
