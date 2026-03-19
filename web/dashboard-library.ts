// dashboard-library.ts - OpenUI Component Library for TheGardener Dashboard
import { defineComponent, createLibrary } from "@openuidev/react-lang";
import { z } from "zod";

// ── Layout Components ────────────────────────────────────────────────────────

const Stack = defineComponent({
  name: "Stack",
  description: "Vertical stack layout — root container for dashboard sections.",
  props: z.object({
    children: z.array(z.any()).optional(),
  }),
  component: ({ props, renderNode }) => (
    <div className="flex flex-col gap-4 p-4">
      {props.children ? renderNode(props.children) : null}
    </div>
  ),
});

// ── Chat Components ─────────────────────────────────────────────────────────

const ChatMessage = defineComponent({
  name: "ChatMessage",
  description: "Single chat message with role-based styling.",
  props: z.object({
    role: z.enum(["user", "assistant", "system"]),
    content: z.string(),
    timestamp: z.string().optional(),
  }),
  component: ({ props }) => {
    const roleStyles = {
      user: "bg-blue-500 text-white ml-auto",
      assistant: "bg-gray-100 text-gray-900 mr-auto",
      system: "bg-yellow-50 text-yellow-900 border border-yellow-200",
    };

    return (
      <div className={`max-w-[80%] rounded-lg px-4 py-2 ${roleStyles[props.role]}`}>
        <div className="text-sm">{props.content}</div>
        {props.timestamp && (
          <div className="text-xs opacity-60 mt-1">{props.timestamp}</div>
        )}
      </div>
    );
  },
});

const ChatFeed = defineComponent({
  name: "ChatFeed",
  description: "Scrollable feed of chat messages.",
  props: z.object({
    messages: z.array(ChatMessage.ref),
  }),
  component: ({ props, renderNode }) => (
    <div className="flex flex-col gap-2 overflow-y-auto max-h-[60vh]">
      {renderNode(props.messages)}
    </div>
  ),
});

const ChatInput = defineComponent({
  name: "ChatInput",
  description: "Text input for composing chat messages.",
  props: z.object({
    placeholder: z.string().optional(),
    value: z.string().optional(),
    disabled: z.boolean().optional(),
  }),
  component: ({ props }) => (
    <div className="flex gap-2">
      <input
        type="text"
        placeholder={props.placeholder || "Type a message..."}
        defaultValue={props.value}
        disabled={props.disabled}
        className="flex-1 px-4 py-2 border rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
      />
      <button
        type="submit"
        disabled={props.disabled}
        className="px-4 py-2 bg-blue-500 text-white rounded-lg hover:bg-blue-600 disabled:opacity-50"
      >
        Send
      </button>
    </div>
  ),
});

// ── Stat / Metric Components ────────────────────────────────────────────────

const StatCard = defineComponent({
  name: "StatCard",
  description: "Single metric tile — label + large value + optional delta.",
  props: z.object({
    label: z.string(),
    value: z.string(),
    delta: z.string().optional(),
    delta_positive: z.boolean().optional(),
  }),
  component: ({ props }) => (
    <div className="bg-white rounded shadow p-4 border">
      <div className="text-gray-500 text-sm">{props.label}</div>
      <div className="text-2xl font-bold mt-1">{props.value}</div>
      {props.delta && (
        <div
          className={`text-xs mt-1 ${
            props.delta_positive ? "text-green-600" : "text-red-600"
          }`}
        >
          {props.delta}
        </div>
      )}
    </div>
  ),
});

const StatGrid = defineComponent({
  name: "StatGrid",
  description: "Responsive grid of StatCard components.",
  props: z.object({
    items: z.array(StatCard.ref),
  }),
  component: ({ props, renderNode }) => (
    <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
      {renderNode(props.items)}
    </div>
  ),
});

// ── Status Badge ─────────────────────────────────────────────────────────────

const StatusBadge = defineComponent({
  name: "StatusBadge",
  description:
    "Colored badge for status labels (active, pending, error, done, running).",
  props: z.object({
    label: z.string(),
    status: z.enum(["active", "pending", "error", "done", "running"]),
  }),
  component: ({ props }) => {
    const colors = {
      active: "bg-green-100 text-green-800",
      pending: "bg-yellow-100 text-yellow-800",
      error: "bg-red-100 text-red-800",
      done: "bg-gray-100 text-gray-800",
      running: "bg-blue-100 text-blue-800",
    };
    return (
      <span
        className={`px-2 py-1 rounded text-xs font-medium ${colors[props.status]}`}
      >
        {props.label}
      </span>
    );
  },
});

// ── Session Card ─────────────────────────────────────────────────────────────

const SessionCard = defineComponent({
  name: "SessionCard",
  description: "Chat session card with metadata.",
  props: z.object({
    id: z.string(),
    created_at: z.string(),
    message_count: z.number(),
    status: z.enum(["active", "archived"]),
  }),
  component: ({ props }) => (
    <div className="bg-white rounded shadow p-4 border hover:shadow-md cursor-pointer">
      <div className="flex items-center justify-between mb-2">
        <span className="font-semibold text-sm">Session {props.id.slice(0, 8)}</span>
        <StatusBadge label={props.status.toUpperCase()} status={props.status} />
      </div>
      <div className="text-xs text-gray-500">
        <div>Messages: {props.message_count}</div>
        <div>Created: {props.created_at}</div>
      </div>
    </div>
  ),
});

// ── Library Export ───────────────────────────────────────────────────────────

export const dashboardLibrary = createLibrary({
  root: "Stack",
  components: [
    Stack,
    ChatMessage,
    ChatFeed,
    ChatInput,
    StatCard,
    StatGrid,
    StatusBadge,
    SessionCard,
  ],
  componentGroups: [
    {
      name: "Chat",
      components: ["ChatMessage", "ChatFeed", "ChatInput"],
      notes: ["Use ChatFeed to wrap multiple ChatMessage components."],
    },
    {
      name: "Stats",
      components: ["StatCard", "StatGrid"],
      notes: [
        "Use StatCard for single metrics.",
        "Use StatGrid for multiple related metrics.",
      ],
    },
    {
      name: "Status",
      components: ["StatusBadge"],
      notes: ["Use StatusBadge inside other components, not as root."],
    },
    {
      name: "Sessions",
      components: ["SessionCard"],
      notes: ["SessionCard for chat session list items."],
    },
  ],
});
