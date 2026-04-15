import os
from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from supabase import create_client, Client
from pydantic import BaseModel
from typing import Optional, List, Any
import json
import asyncio
import aiohttp

from api.conversations import router as conversations_router

app = FastAPI(title="Nova Chat API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:4173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

supabase_url = os.getenv("SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_ANON_KEY")
supabase: Client = create_client(supabase_url, supabase_key)


def get_user_id_from_token(token: str) -> str:
    import jwt

    try:
        payload = jwt.decode(token, options={"verify_signature": False})
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        return user_id
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")


app.include_router(conversations_router)

PROVIDER_CONFIG = {
    "ollama": {"baseURL": "http://localhost:11434"},
    "glm": {"baseURL": "https://open.bigmodel.cn/api/paas/v4"},
    "qwen": {"baseURL": "https://dashscope.aliyuncs.com/api/v1"},
    "kimi": {"baseURL": "https://api.moonshot.cn/v1"},
    "anthropic": {"baseURL": "https://api.anthropic.com/v1"},
    "openai": {"baseURL": "https://api.openai.com/v1"},
    "google": {"baseURL": "https://generativelanguage.googleapis.com/v1"},
}


def get_provider(model: str) -> str:
    if model in ["llama3", "mistral", "codellama", "qwen2.5", "phi3"]:
        return "ollama"
    if "glm" in model:
        return "glm"
    if "qwen" in model:
        return "qwen"
    if "kimi" in model or "moonshot" in model:
        return "kimi"
    if "claude" in model or "anthropic" in model:
        return "anthropic"
    if "gpt" in model:
        return "openai"
    if "gemini" in model:
        return "google"
    return "glm"


def to_provider_messages(messages: List[dict]) -> List[dict]:
    return [
        {
            "role": msg["role"],
            "content": "".join(
                p["text"] for p in msg.get("parts", []) if p.get("type") == "text"
            )
            if isinstance(msg.get("parts"), list)
            else msg.get("content", ""),
        }
        for msg in messages
    ]


class ChatRequest(BaseModel):
    messages: List[dict]
    model: str = "glm-4-flash"
    conversationId: Optional[str] = None
    apiKeys: Optional[dict] = None


class MessageCreate(BaseModel):
    conversation_id: str
    role: str
    content: str


@app.get("/api/health")
async def health():
    return {"status": "ok"}


async def stream_ollama_response(model: str, messages: list, on_complete):
    url = "http://localhost:11434/api/chat"
    payload = {
        "model": model,
        "messages": [{"role": m["role"], "content": m["content"]} for m in messages],
        "stream": True,
    }

    async with aiohttp.ClientSession() as session:
        async with session.post(url, json=payload) as response:
            if response.status != 200:
                raise HTTPException(status_code=response.status, detail="Ollama error")

            full_text = ""
            async for line in response.content:
                if line:
                    try:
                        data = json.loads(line)
                        content = data.get("message", {}).get("content", "")
                        if content:
                            full_text += content
                            yield f"data: {json.dumps({'type': 'text-delta', 'delta': content})}\n\n"
                        if data.get("done"):
                            break
                    except:
                        pass

            await on_complete(full_text)


async def stream_openai_response(client, model: str, messages: list, on_complete):
    full_text = ""
    stream = await client.chat.completions.create(
        model=model,
        messages=messages,
        stream=True,
    )

    async for chunk in stream:
        content = chunk.choices[0].delta.content or ""
        if content:
            full_text += content
            yield f"data: {json.dumps({'type': 'text-delta', 'delta': content})}\n\n"

    await on_complete(full_text)


@app.post("/api/chat")
async def chat(req: ChatRequest, request: Request):
    try:
        auth_header = request.headers.get("Authorization")
        if not auth_header:
            raise HTTPException(status_code=401, detail="No authorization")

        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid user")

        provider = get_provider(req.model)

        async def on_complete(text: str):
            if req.conversationId:
                supabase.table("messages").insert(
                    {
                        "conversation_id": req.conversationId,
                        "role": "assistant",
                        "content": text,
                    }
                ).execute()
                supabase.table("conversations").update({"updated_at": "now()"}).eq(
                    "id", req.conversationId
                ).execute()

        messages = to_provider_messages(req.messages)

        if provider == "ollama":

            async def generator():
                async for chunk in stream_ollama_response(
                    req.model, messages, on_complete
                ):
                    yield chunk
                yield "data: [DONE]\n\n"

            return StreamingResponse(generator(), media_type="text/event-stream")

        api_key = None
        if req.apiKeys and req.apiKeys.get(provider):
            api_key = req.apiKeys[provider]

        if provider == "glm":
            if not api_key:
                api_key = os.getenv("GLM_API_KEY")
            base_url = PROVIDER_CONFIG["glm"]["baseURL"]
        elif provider == "qwen":
            if not api_key:
                api_key = os.getenv("QWEN_API_KEY")
            base_url = PROVIDER_CONFIG["qwen"]["baseURL"]
        elif provider == "kimi":
            if not api_key:
                api_key = os.getenv("KIMI_API_KEY")
            base_url = PROVIDER_CONFIG["kimi"]["baseURL"]
        elif provider == "anthropic":
            if not api_key:
                api_key = os.getenv("ANTHROPIC_API_KEY")
            base_url = PROVIDER_CONFIG["anthropic"]["baseURL"]
        else:
            base_url = "https://api.openai.com/v1"

        if not api_key:
            raise HTTPException(
                status_code=400, detail=f"API key for {provider} required"
            )

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key, base_url=base_url)

        async def generator():
            async for chunk in stream_openai_response(
                client, req.model, messages, on_complete
            ):
                yield chunk
            yield "data: [DONE]\n\n"

        return StreamingResponse(generator(), media_type="text/event-stream")

    except Exception as e:
        print(f"Chat error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/messages/{conversation_id}")
async def get_messages(conversation_id: str, request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        response = (
            supabase.table("messages")
            .select("id, role, content, created_at")
            .eq("conversation_id", conversation_id)
            .order("created_at", ascending=True)
            .execute()
        )
        return response.data or []
    except Exception as e:
        print(f"Error fetching messages: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/messages")
async def create_message(data: MessageCreate, request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        response = (
            supabase.table("messages")
            .insert(
                {
                    "conversation_id": data.conversation_id,
                    "role": data.role,
                    "content": data.content,
                }
            )
            .execute()
        )

        if response.data:
            return response.data[0]
        raise HTTPException(status_code=500, detail="Failed to create message")
    except Exception as e:
        print(f"Error creating message: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
