from pydantic import BaseModel


class GoogleConnectResponse(BaseModel):
    connect_url: str


class GoogleStatusResponse(BaseModel):
    connected: bool
    email: str | None
