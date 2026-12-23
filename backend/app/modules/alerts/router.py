import uuid

from fastapi import APIRouter

from app.deps import DB, Auth
from app.modules.alerts import channels, schemas
from app.modules.auth.schemas import MessageResponse, TokenRequest

router = APIRouter(prefix="/notification-channels", tags=["alert addresses"])


@router.get("", response_model=list[schemas.ChannelResponse])
def list_channels(organization_id: uuid.UUID, db: DB, auth: Auth):
    return channels.list_channels(db, auth.user, organization_id)


@router.post("", response_model=schemas.ChannelResponse, status_code=201)
def add_channel(body: schemas.ChannelCreate, db: DB, auth: Auth):
    return channels.add_channel(db, auth.user, body.organization_id, body.destination)


@router.delete("/{channel_id}", status_code=204)
def remove_channel(channel_id: uuid.UUID, db: DB, auth: Auth):
    channels.remove_channel(db, auth.user, channel_id)


# No login here: the person who owns the mailbox may not have an account.
@router.post("/verify", response_model=MessageResponse)
def verify_channel(body: TokenRequest, db: DB):
    channels.verify_channel(db, body.token)
    return {"message": "This address will now receive alerts"}
