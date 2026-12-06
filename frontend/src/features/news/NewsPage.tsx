import { PageHeader, LoadingSpinner } from "../../components";
import { useNews } from "../../hooks/useNews";
import { useSwipeTabs } from "../../hooks/useSwipeTabs";

export default function NewsPage() {
  const { data, isLoading } = useNews();
  const swipe = useSwipeTabs("/weather", null);
  const stories = data?.stories ?? [];

  return (
    <div {...swipe} className="space-y-4 touch-pan-y font-news">
      <PageHeader title="News" />
      <p className="text-sm text-text-muted -mt-2 font-weather">
        Today's briefing · swipe for Weather
      </p>

      {isLoading && <LoadingSpinner />}
      {!isLoading && stories.length === 0 && (
        <p className="text-text-muted">No headlines available right now.</p>
      )}

      <div className="space-y-4">
        {stories.map((story) => (
          <article
            key={story.id}
            className="rounded-2xl border border-border bg-surface p-5 shadow-sm"
          >
            <h2 className="text-xl sm:text-2xl font-bold text-text leading-snug">
              {story.title}
            </h2>
            <div className="mt-4 space-y-3 text-[0.95rem] sm:text-base leading-relaxed text-text">
              {story.body.split("\n\n").map((paragraph) => (
                <p key={`${story.id}-${paragraph.slice(0, 32)}`}>{paragraph}</p>
              ))}
            </div>
            <div className="mt-5 pt-3 border-t border-border">
              <p className="text-xs font-semibold uppercase tracking-wide text-text-muted mb-2">
                Sources
              </p>
              <ul className="space-y-1">
                {story.sources.map((source) => (
                  <li key={`${story.id}-${source.name}`}>
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-sm text-primary underline-offset-2 hover:underline"
                    >
                      {source.name}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </article>
        ))}
      </div>

      {data?.source_note && (
        <p className="text-xs text-text-muted pb-4 leading-relaxed">{data.source_note}</p>
      )}
    </div>
  );
}