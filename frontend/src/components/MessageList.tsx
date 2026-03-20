import type { Message } from "../lib/types";

type Props = {
  messages: Message[];
};

export function MessageList({ messages }: Props) {
  return (
    <div className="message-list">
      {messages.map((message) => (
        <article key={message.id} className={`message-card ${message.role}`}>
          <div className="message-role">{message.role === "assistant" ? "Assistant" : "You"}</div>
          <p>{message.text}</p>
          {message.meta ? <span className="message-meta">{message.meta}</span> : null}
        </article>
      ))}
    </div>
  );
}
