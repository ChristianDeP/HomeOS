from pydantic import BaseModel, Field


class NewsSource(BaseModel):
    name: str
    url: str


class NewsStory(BaseModel):
    id: str
    title: str
    summary: str
    body: str
    sources: list[NewsSource] = Field(default_factory=list)


class NewsFeedResponse(BaseModel):
    stories: list[NewsStory]
    source_note: str = (
        "Stories are clustered from UK RSS feeds (BBC News, The Guardian, Sky News, "
        "The Independent). No API key. Multi-paragraph briefings merge and lightly "
        "rephrase facts taken only from those feeds' descriptions — nothing is "
        "invented, and full articles are not republished."
    )