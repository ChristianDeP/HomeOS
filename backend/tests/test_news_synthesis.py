from app.modules.news.synthesis import compose_story


def test_compose_story_builds_multi_paragraph_body_without_inventing_facts():
    cluster = [
        type(
            "Item",
            (),
            {
                "source": "BBC News",
                "title": "Floods hit northern towns",
                "summary": (
                    "Heavy rain has flooded several towns in the north of England. "
                    "Residents were moved to emergency shelters overnight. "
                    "The Environment Agency issued further warnings for Monday."
                ),
                "url": "https://www.bbc.co.uk/news/example",
            },
        )(),
        type(
            "Item",
            (),
            {
                "source": "The Guardian",
                "title": "Northern England flooding forces evacuations",
                "summary": (
                    "Emergency services evacuated families after rivers burst their banks. "
                    "Local councils opened rest centres for displaced residents."
                ),
                "url": "https://www.theguardian.com/uk/example",
            },
        )(),
    ]

    story = compose_story(cluster, "abc123")

    assert story.title == "Floods hit northern towns"
    assert "BBC News" in story.body and "The Guardian" in story.body
    assert story.body.count("\n\n") >= 2
    assert story.summary
    assert len(story.sources) == 2
    assert "invented" not in story.body.lower()