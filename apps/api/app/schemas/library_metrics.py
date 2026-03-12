from pydantic import BaseModel


class LibraryAddMetricItem(BaseModel):
    templateId: str
    addCount: int


class LibraryAddMetricsResponse(BaseModel):
    items: list[LibraryAddMetricItem]
