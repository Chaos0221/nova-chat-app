from fastapi import APIRouter, HTTPException, Request
from supabase import create_client
import os
from dotenv import load_dotenv

load_dotenv()
from typing import Optional, List
from pydantic import BaseModel

router = APIRouter()

supabase_url = os.getenv("SUPABASE_URL")
supabase_key = os.getenv("SUPABASE_ANON_KEY")
supabase = create_client(supabase_url, supabase_key)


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


class ConversationCreate(BaseModel):
    title: str
    model: str = "glm-4-flash"


class ConversationUpdate(BaseModel):
    title: Optional[str] = None


@router.get("/api/conversations")
async def get_conversations(request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        response = (
            supabase.table("conversations")
            .select("id, title, updated_at, model")
            .eq("user_id", user_id)
            .order("updated_at", desc=True)
            .limit(50)
            .execute()
        )
        return response.data or []
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error fetching conversations: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/api/conversations")
async def create_conversation(data: ConversationCreate, request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        response = (
            supabase.table("conversations")
            .insert(
                {
                    "user_id": user_id,
                    "title": data.title,
                    "model": data.model,
                }
            )
            .execute()
        )

        if response.data:
            return response.data[0]
        raise HTTPException(status_code=500, detail="Failed to create conversation")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error creating conversation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/api/conversations/{conversation_id}")
async def get_conversation(conversation_id: str, request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        response = (
            supabase.table("conversations")
            .select("*")
            .eq("id", conversation_id)
            .eq("user_id", user_id)
            .execute()
        )

        if response.data:
            return response.data[0]
        raise HTTPException(status_code=404, detail="Conversation not found")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error fetching conversation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/api/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: str, data: ConversationUpdate, request: Request
):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        update_data = {"updated_at": "now"}
        if data.title:
            update_data["title"] = data.title

        response = (
            supabase.table("conversations")
            .update(update_data)
            .eq("id", conversation_id)
            .eq("user_id", user_id)
            .execute()
        )

        if response.data:
            return response.data[0]
        raise HTTPException(status_code=404, detail="Conversation not found")
    except HTTPException:
        raise
    except Exception as e:
        print(f"Error updating conversation: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/api/conversations/{conversation_id}")
async def delete_conversation(conversation_id: str, request: Request):
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        raise HTTPException(status_code=401, detail="No authorization")

    try:
        token = auth_header.replace("Bearer ", "")
        user_id = get_user_id_from_token(token)

        supabase.table("conversations").delete().eq("id", conversation_id).eq(
            "user_id", user_id
        ).execute()

        return {"success": True}
    except Exception as e:
        print(f"Error deleting conversation: {e}")
        raise HTTPException(status_code=500, detail=str(e))
