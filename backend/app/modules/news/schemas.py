from pydantic import BaseModel, Field


class NewsSource(BaseModel):
    name: str
    url: str


class NewsStory(BaseModel):
    id: str
    title: str
    summary: str
    sources: list[NewsSource] = Field(default_factory=list)


class NewsFeedResponse(BaseModel):
    stories: list[NewsStory]
    source_note: str = (
        "Headlines and short descriptions come from the BBC News and The Guardian UK "
        "RSS feeds. No API key. Summaries are taken from the publishers' own feed text; "
        "nothing is invented."
    )
