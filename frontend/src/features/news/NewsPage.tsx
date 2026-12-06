import { PageHeader, LoadingSpinner } from "../../components";
import { useNews } from "../../hooks/useNews";
import { useSwipeTabs } from "../../hooks/useSwipeTabs";

export default function NewsPage() {
  const { data, isLoading } = useNews();
  const swipe = useSwipeTabs("/weather", null);
  const stories = data?.stories ?? [];

  return (
    <div {...swipe} className="space-y-4 touch-pan-y">
      <PageHeader title="News" />
      <p className="text-sm text-text-muted -mt-2">Today's big stories · swipe for Weather</p>

      {isLoading && <LoadingSpinner />}
      {!isLoading && stories.length === 0 && (
        <p className="text-text-muted">No headlines available right now.</p>
      )}

      <div className="space-y-3">
        {stories.map((story) => (
          <article key={story.id} className="rounded-2xl border border-border bg-surface p-4">
            <h2 className="text-lg font-semibold text-text">{story.title}</h2>
            <p className="text-sm text-text-muted mt-2 leading-relaxed">{story.summary}</p>
            <div className="mt-3 pt-2 border-t border-border">
              <p className="text-xs font-semibold text-text-muted mb-1">Sources</p>
              <ul className="space-y-1">
                {story.sources.map((source) => (
                  <li key={`${story.id}-${source.name}`}>
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-sm text-primary"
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
        <p className="text-xs text-text-muted pb-4">{data.source_note}</p>
      )}
    </div>
  );
}
