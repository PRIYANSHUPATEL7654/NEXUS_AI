import type { AssistantAction, AssistantArea, AssistantResult, ConversationMessage } from "../../api/assistant";
import { SourcePoints } from "../SourcePoints";
import { ActionCard } from "./ActionCard";

export const AREA_NAMES: Record<AssistantArea, string> = {
  documents: "Answered from your documents", money: "Answered from your money records", work: "Answered from your tasks",
  learn: "Answered from your learning progress", brief: "Your daily brief", general: "General answer", action: "Proposed change",
  not_possible: "Not possible here", memory: "Memory",
};

function Result({ result, fallback }: { result?: AssistantResult; fallback: string }) {
  const lines = [...(result?.explanation ?? []), ...(result?.lines ?? [])];
  return <>
    {result?.title && <h3>{result.title}</h3>}
    {result?.points ? result.points.length ? <SourcePoints points={result.points}/> : <p>{result.message}</p>
      : lines.length > 1 ? <ul>{lines.map((line, index) => <li key={index}>{line}</li>)}</ul>
      : <p>{lines[0] ?? fallback}</p>}
    {result?.label && <p className="muted chat-label">{result.label}</p>}
  </>;
}

type Props = { message: ConversationMessage; previous?: string; token?: string; action?: AssistantAction; onDecided?: (action: AssistantAction) => void };

/** One turn. An answer shows which part of NEXUS gave it and, for a follow-up, the question it understood. */
export function AssistantMessage({ message, previous, token, action, onDecided }: Props) {
  if (message.role === "user") return <div className="chat-turn mine"><p>{message.content}</p></div>;
  const { area, understood, result } = message.details;
  return <div className="chat-turn theirs">
    {area && !result?.parts && <p className="chat-source">{AREA_NAMES[area]}{understood && previous && understood !== previous ? <> · understood as “{understood}”</> : null}</p>}
    {result?.parts ? result.parts.map((part, index) => <section className="chat-part" key={index}>
      <p className="chat-source">{AREA_NAMES[part.area]} · {part.question}</p><Result result={part.result} fallback=""/>
    </section>) : <Result result={result} fallback={message.content}/>}
    {action && token && onDecided && <ActionCard token={token} action={action} onDecided={onDecided}/>}
  </div>;
}
