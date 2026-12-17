import type { AssistantArea, ConversationMessage } from "../../api/assistant";
import { SourcePoints } from "../SourcePoints";

export const AREA_NAMES: Record<AssistantArea, string> = {
  documents: "Answered from your documents", money: "Answered from your money records", work: "Answered from your tasks",
  learn: "Answered from your learning progress", brief: "Your daily brief", general: "General answer", not_possible: "Not possible here", memory: "Memory",
};

/** One turn. An answer shows which part of NEXUS gave it and, for a follow-up, the question it understood. */
export function AssistantMessage({ message, previous }: { message: ConversationMessage; previous?: string }) {
  if (message.role === "user") return <div className="chat-turn mine"><p>{message.content}</p></div>;
  const { area, understood, result } = message.details;
  const lines = [...(result?.explanation ?? []), ...(result?.lines ?? [])];
  return <div className="chat-turn theirs">
    {area && <p className="chat-source">{AREA_NAMES[area]}{understood && previous && understood !== previous ? <> · understood as “{understood}”</> : null}</p>}
    {result?.title && <h3>{result.title}</h3>}
    {result?.points ? result.points.length ? <SourcePoints points={result.points}/> : <p>{result.message}</p>
      : lines.length > 1 ? <ul>{lines.map((line, index) => <li key={index}>{line}</li>)}</ul>
      : <p>{lines[0] ?? message.content}</p>}
    {result?.label && <p className="muted chat-label">{result.label}</p>}
  </div>;
}
