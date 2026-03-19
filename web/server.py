"""
Chat Server for TheGardener - FastAPI + WebSocket streaming.

Provides:
- POST /api/chat/session - Create new chat session
- GET /api/chat/sessions - List all sessions
- GET /api/chat/{session_id}/history - Get conversation history
- POST /api/chat/{session_id}/message - Send message, stream response via SSE
- WS /api/chat/{session_id}/ws - WebSocket for real-time streaming
"""

import json
import logging
import asyncio
from datetime import datetime
from pathlib import Path
from typing import Optional, AsyncIterator
from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
import duckdb

from thegardener.harness import AgentHarness, HarnessConfig

logger = logging.getLogger("thegardener.chat")

# ============================================================================
# Configuration
# ============================================================================

app = FastAPI(title="TheGardener Chat API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# Data Models
# ============================================================================


class ChatSession(BaseModel):
    """Chat session model."""

    id: str = Field(default_factory=lambda: str(uuid4()))
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    message_count: int = 0
    metadata: dict = Field(default_factory=dict)


class ChatMessage(BaseModel):
    """Chat message request."""

    content: str
    metadata: dict = Field(default_factory=dict)


class ChatResponse(BaseModel):
    """Chat response chunk for streaming."""

    content: str
    session_id: str
    agent_id: Optional[str] = None
    done: bool = False


# ============================================================================
# Database Setup
# ============================================================================


class ChatDatabase:
    """DuckDB-backed chat session storage."""

    def __init__(self, db_path: str = "thegardener_memory.db"):
        self.db = duckdb.connect(db_path)
        self._init_schema()

    def _init_schema(self):
        """Initialize chat session schema."""
        self.db.execute("""
            CREATE TABLE IF NOT EXISTS chat_session (
                id VARCHAR PRIMARY KEY,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                message_count INTEGER DEFAULT 0,
                metadata JSON,
                status VARCHAR DEFAULT 'active'
            )
        """)

        self.db.execute("""
            CREATE TABLE IF NOT EXISTS chat_message (
                id VARCHAR DEFAULT gen_random_uuid() PRIMARY KEY,
                session_id VARCHAR NOT NULL,
                role VARCHAR NOT NULL,          -- 'user' or 'assistant'
                content VARCHAR NOT NULL,
                metadata JSON,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (session_id) REFERENCES chat_session(id)
            )
        """)

    def create_session(self, metadata: dict = None) -> ChatSession:
        """Create a new chat session."""
        session = ChatSession(metadata=metadata or {})
        self.db.execute(
            """
            INSERT INTO chat_session (id, metadata)
            VALUES ($1, $2)
        """,
            [session.id, json.dumps(session.metadata)],
        )
        return session

    def get_session(self, session_id: str) -> Optional[ChatSession]:
        """Get a session by ID."""
        row = self.db.execute(
            """
            SELECT id, created_at, updated_at, message_count, metadata
            FROM chat_session
            WHERE id = $1
        """,
            [session_id],
        ).fetchone()

        if not row:
            return None

        return ChatSession(
            id=row[0],
            created_at=row[1],
            updated_at=row[2],
            message_count=row[3],
            metadata=json.loads(row[4]) if row[4] else {},
        )

    def list_sessions(self, limit: int = 50) -> list[ChatSession]:
        """List all sessions."""
        rows = self.db.execute(
            """
            SELECT id, created_at, updated_at, message_count, metadata
            FROM chat_session
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT $1
        """,
            [limit],
        ).fetchall()

        return [
            ChatSession(
                id=r[0],
                created_at=r[1],
                updated_at=r[2],
                message_count=r[3],
                metadata=json.loads(r[4]) if r[4] else {},
            )
            for r in rows
        ]

    def add_message(
        self, session_id: str, role: str, content: str, metadata: dict = None
    ) -> str:
        """Add a message to a session."""
        result = self.db.execute(
            """
            INSERT INTO chat_message (session_id, role, content, metadata)
            VALUES ($1, $2, $3, $4)
            RETURNING id
        """,
            [session_id, role, content, json.dumps(metadata) if metadata else None],
        ).fetchone()

        # Update session message count and timestamp
        self.db.execute(
            """
            UPDATE chat_session
            SET message_count = message_count + 1,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = $1
        """,
            [session_id],
        )

        return result[0]

    def get_history(self, session_id: str, limit: int = 50) -> list[dict]:
        """Get conversation history."""
        rows = self.db.execute(
            """
            SELECT role, content, created_at, metadata
            FROM chat_message
            WHERE session_id = $1
            ORDER BY created_at ASC
            LIMIT $1
        """,
            [session_id, limit],
        ).fetchall()

        return [
            {
                "role": r[0],
                "content": r[1],
                "created_at": r[2],
                "metadata": json.loads(r[3]) if r[3] else None,
            }
            for r in rows
        ]

    def close(self):
        """Close database connection."""
        self.db.close()


# ============================================================================
# Chat Server
# ============================================================================


class ChatServer:
    """Chat server that integrates with TheGardener harness."""

    def __init__(self, harness: AgentHarness, db: ChatDatabase):
        self.harness = harness
        self.db = db
        self._sessions: dict[str, ChatSession] = {}

    def create_session(self, metadata: dict = None) -> ChatSession:
        """Create a new chat session."""
        session = self.db.create_session(metadata)
        self._sessions[session.id] = session
        logger.info(f"Created chat session: {session.id}")
        return session

    def get_session(self, session_id: str) -> Optional[ChatSession]:
        """Get or load a session."""
        if session_id not in self._sessions:
            self._sessions[session_id] = self.db.get_session(session_id)
        return self._sessions.get(session_id)

    async def stream_message(
        self, session_id: str, content: str
    ) -> AsyncIterator[str]:
        """
        Stream a message through TheGardener and yield response chunks.

        TheGardener classifies the message and delegates to appropriate skill agents.
        Responses are streamed as SSE chunks.
        """
        session = self.get_session(session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Session not found")

        # Store user message
        self.db.add_message(session_id, "user", content)

        # Get TheGardener
        gardener = self.harness.get_agent("gardener")
        if not gardener:
            gardener = self.harness.create_gardener()

        # Store user message in history
        gardener.add_to_history("user", content)

        # Execute TheGardener - it will classify and delegate
        try:
            # Build context with conversation history
            history = self.db.get_history(session_id, limit=10)
            context = "\n".join(
                f"{m['role']}: {m['content']}" for m in history[-5:]
            )

            # TheGardener processes and delegates
            response = gardener(
                f"Chat message from user: {content}\n\nContext:\n{context}",
                task_type="chat",
            )

            # Stream response in chunks (simulate streaming for now)
            chunks = response.split("\n")
            for i, chunk in enumerate(chunks):
                if chunk.strip():
                    yield json.dumps(
                        {
                            "content": chunk,
                            "session_id": session_id,
                            "done": i == len(chunks) - 1,
                        }
                    )
                    await asyncio.sleep(0.05)  # Simulate streaming delay

            # Store assistant response
            self.db.add_message(session_id, "assistant", response)
            gardener.add_to_history("assistant", response)

        except Exception as e:
            logger.error(f"Error processing message: {e}")
            yield json.dumps(
                {
                    "content": f"Error: {str(e)}",
                    "session_id": session_id,
                    "done": True,
                }
            )

    async def websocket_stream(
        self, session_id: str, websocket: WebSocket
    ) -> None:
        """Handle WebSocket streaming for a chat session."""
        await websocket.accept()

        try:
            while True:
                data = await websocket.receive_json()
                content = data.get("content")

                if not content:
                    continue

                # Stream response via WebSocket
                async for chunk in self.stream_message(session_id, content):
                    await websocket.send_json(json.loads(chunk))

        except WebSocketDisconnect:
            logger.info(f"WebSocket disconnected for session: {session_id}")
        except Exception as e:
            logger.error(f"WebSocket error: {e}")
            await websocket.send_json({"error": str(e)})


# ============================================================================
# Global State
# ============================================================================

harness: Optional[AgentHarness] = None
chat_db: Optional[ChatDatabase] = None
chat_server: Optional[ChatServer] = None


@app.on_event("startup")
async def startup_event():
    """Initialize harness and chat server on startup."""
    global harness, chat_db, chat_server

    harness = AgentHarness()
    harness.create_gardener()

    chat_db = ChatDatabase()
    chat_server = ChatServer(harness, chat_db)

    logger.info("Chat server started")


@app.on_event("shutdown")
async def shutdown_event():
    """Cleanup on shutdown."""
    global harness, chat_db

    if harness:
        harness.shutdown()
    if chat_db:
        chat_db.close()


# ============================================================================
# API Routes
# ============================================================================


@app.post("/api/chat/session", response_model=ChatSession)
async def create_chat_session(metadata: dict = None):
    """Create a new chat session."""
    return chat_server.create_session(metadata)


@app.get("/api/chat/sessions", response_model=list[ChatSession])
async def list_chat_sessions(limit: int = 50):
    """List all active chat sessions."""
    return chat_server.db.list_sessions(limit)


@app.get("/api/chat/{session_id}/history")
async def get_chat_history(session_id: str, limit: int = 50):
    """Get conversation history for a session."""
    session = chat_server.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return chat_server.db.get_history(session_id, limit)


@app.post("/api/chat/{session_id}/message")
async def send_message(session_id: str, message: ChatMessage):
    """
    Send a message and stream the response via SSE.

    Returns text/event-stream for server-sent events.
    """

    async def generate() -> AsyncIterator[str]:
        async for chunk in chat_server.stream_message(session_id, message.content):
            yield f"data: {chunk}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.websocket("/api/chat/{session_id}/ws")
async def websocket_endpoint(session_id: str, websocket: WebSocket):
    """WebSocket endpoint for real-time chat streaming."""
    session = chat_server.get_session(session_id)
    if not session:
        await websocket.close(code=4004, reason="Session not found")
        return

    await chat_server.websocket_stream(session_id, websocket)


# ============================================================================
# Health Check
# ============================================================================


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "ok", "service": "thegardener-chat"}


# ============================================================================
# CLI Entry Point
# ============================================================================


def main():
    """Run the chat server."""
    import uvicorn

    uvicorn.run(
        "server:app",
        host="0.0.0.0",
        port=8420,
        reload=True,
        log_level="info",
    )


if __name__ == "__main__":
    main()
