// ChatApp.tsx - React Chat UI for TheGardener
import React, { useState, useEffect, useRef } from "react";
import { dashboardLibrary } from "./dashboard-library";
import { OpenUIStreamRenderer } from "@openuidev/react-lang";

// API base URL
const API_BASE = "http://localhost:8420";

interface Message {
  role: "user" | "assistant" | "system";
  content: string;
  timestamp?: string;
}

interface ChatSession {
  id: string;
  created_at: string;
  updated_at: string;
  message_count: number;
  metadata: Record<string, unknown>;
}

// Fetch chat sessions
async function fetchSessions(): Promise<ChatSession[]> {
  const res = await fetch(`${API_BASE}/api/chat/sessions`);
  return res.json();
}

// Create new chat session
async function createSession(): Promise<ChatSession> {
  const res = await fetch(`${API_BASE}/api/chat/session`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  });
  return res.json();
}

// Fetch conversation history
async function fetchHistory(sessionId: string): Promise<Message[]> {
  const res = await fetch(`${API_BASE}/api/chat/${sessionId}/history`);
  const data = await res.json();
  return data.map((m: { role: string; content: string; created_at: string }) => ({
    role: m.role as "user" | "assistant" | "system",
    content: m.content,
    timestamp: m.created_at,
  }));
}

// Send message via SSE streaming
async function* streamMessage(
  sessionId: string,
  content: string
): AsyncGenerator<string> {
  const res = await fetch(`${API_BASE}/api/chat/${sessionId}/message`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content }),
  });

  const reader = res.body?.getReader();
  const decoder = new TextDecoder();

  if (!reader) return;

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const text = decoder.decode(value);
    const lines = text.split("\n");

    for (const line of lines) {
      if (line.startsWith("data: ")) {
        const data = line.slice(6);
        if (data === "[DONE]") return;

        try {
          const parsed = JSON.parse(data);
          if (parsed.content) yield parsed.content;
        } catch {
          // Ignore parse errors
        }
      }
    }
  }
}

// Main ChatApp Component
export default function ChatApp() {
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [currentSession, setCurrentSession] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isStreaming, setIsStreaming] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Load sessions on mount
  useEffect(() => {
    fetchSessions().then(setSessions);
  }, []);

  // Load history when session changes
  useEffect(() => {
    if (currentSession) {
      fetchHistory(currentSession.id).then(setMessages);
    }
  }, [currentSession]);

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  // Create new session
  const handleNewSession = async () => {
    const session = await createSession();
    setSessions((prev) => [session, ...prev]);
    setCurrentSession(session);
    setMessages([]);
  };

  // Select session
  const handleSelectSession = (session: ChatSession) => {
    setCurrentSession(session);
  };

  // Send message
  const handleSendMessage = async () => {
    if (!currentSession || !inputValue.trim() || isLoading) return;

    const content = inputValue.trim();
    setInputValue("");
    setIsLoading(true);
    setIsStreaming(true);

    // Add user message immediately
    const userMessage: Message = {
      role: "user",
      content,
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMessage]);

    // Stream assistant response
    const assistantMessage: Message = {
      role: "assistant",
      content: "",
      timestamp: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, assistantMessage]);

    try {
      let accumulated = "";
      for await (const chunk of streamMessage(currentSession.id, content)) {
        accumulated += chunk;
        setMessages((prev) =>
          prev.map((m, i) =>
            i === prev.length - 1 && m.role === "assistant"
              ? { ...m, content: accumulated }
              : m
          )
        );
      }
    } catch (error) {
      console.error("Stream error:", error);
      setMessages((prev) =>
        prev.map((m, i) =>
          i === prev.length - 1 && m.role === "assistant"
            ? { ...m, content: "Error: Failed to get response" }
            : m
        )
      );
    }

    setIsLoading(false);
    setIsStreaming(false);

    // Refresh sessions to update message count
    fetchSessions().then(setSessions);
  };

  // Handle Enter key
  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSendMessage();
    }
  };

  return (
    <div className="flex h-screen bg-gray-50">
      {/* Sidebar - Sessions List */}
      <div className="w-64 bg-white border-r p-4 overflow-y-auto">
        <div className="flex items-center justify-between mb-4">
          <h2 className="font-bold text-lg">Chat Sessions</h2>
          <button
            onClick={handleNewSession}
            className="p-1 bg-blue-500 text-white rounded hover:bg-blue-600"
            title="New session"
          >
            +
          </button>
        </div>
        <div className="flex flex-col gap-2">
          {sessions.map((session) => (
            <div
              key={session.id}
              onClick={() => handleSelectSession(session)}
              className={`p-3 rounded border cursor-pointer hover:shadow-sm ${
                currentSession?.id === session.id
                  ? "bg-blue-50 border-blue-300"
                  : "bg-white"
              }`}
            >
              <div className="text-sm font-medium truncate">
                Session {session.id.slice(0, 8)}
              </div>
              <div className="text-xs text-gray-500">
                {session.message_count} messages
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Main Chat Area */}
      <div className="flex-1 flex flex-col">
        {/* Header */}
        <div className="bg-white border-b p-4">
          <h1 className="text-xl font-bold">
            {currentSession
              ? `Session ${currentSession.id.slice(0, 8)}`
              : "TheGardener Chat"}
          </h1>
          <p className="text-sm text-gray-500">
            {currentSession
              ? `${currentSession.message_count} messages`
              : "Select or create a session to start chatting"}
          </p>
        </div>

        {/* Messages Feed */}
        <div className="flex-1 overflow-y-auto p-4">
          {!currentSession ? (
            <div className="text-center text-gray-500 mt-8">
              <p>No session selected</p>
              <button
                onClick={handleNewSession}
                className="mt-4 px-4 py-2 bg-blue-500 text-white rounded hover:bg-blue-600"
              >
                Create New Session
              </button>
            </div>
          ) : (
            <div className="flex flex-col gap-2">
              {messages.map((msg, i) => (
                <div
                  key={i}
                  className={`flex ${
                    msg.role === "user" ? "justify-end" : "justify-start"
                  }`}
                >
                  <div
                    className={`max-w-[80%] rounded-lg px-4 py-2 ${
                      msg.role === "user"
                        ? "bg-blue-500 text-white"
                        : msg.role === "system"
                        ? "bg-yellow-50 text-yellow-900 border border-yellow-200"
                        : "bg-gray-100 text-gray-900"
                    }`}
                  >
                    <div className="text-sm whitespace-pre-wrap">
                      {msg.content}
                    </div>
                    {msg.timestamp && (
                      <div className="text-xs opacity-60 mt-1">
                        {new Date(msg.timestamp).toLocaleTimeString()}
                      </div>
                    )}
                  </div>
                </div>
              ))}
              {isStreaming && (
                <div className="flex justify-start">
                  <div className="bg-gray-100 rounded-lg px-4 py-2">
                    <div className="flex gap-1">
                      <div className="w-2 h-2 bg-gray-400 rounded-full animate-bounce" />
                      <div
                        className="w-2 h-2 bg-gray-400 rounded-full animate-bounce"
                        style={{ animationDelay: "0.1s" }}
                      />
                      <div
                        className="w-2 h-2 bg-gray-400 rounded-full animate-bounce"
                        style={{ animationDelay: "0.2s" }}
                      />
                    </div>
                  </div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
          )}
        </div>

        {/* Input Area */}
        <div className="bg-white border-t p-4">
          <div className="flex gap-2">
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              onKeyDown={handleKeyDown}
              placeholder="Type a message..."
              disabled={!currentSession || isLoading}
              className="flex-1 px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
            <button
              onClick={handleSendMessage}
              disabled={!currentSession || isLoading || !inputValue.trim()}
              className="px-4 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 disabled:opacity-50"
            >
              {isLoading ? "..." : "Send"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
