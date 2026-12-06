import { useNavigate } from "react-router-dom";
import { Card, LoadingSpinner } from "../../components";
import { useNews } from "../../hooks/useNews";

export default function NewsHeadlinesCard() {
  const navigate = useNavigate();
  const { data, isLoading } = useNews();
  const headlines = (data?.stories ?? []).slice(0, 5);

  return (
    <div className="h-full min-h-[11rem]">
      <Card title="News" onClick={() => navigate("/news")}>
        {isLoading ? (
          <LoadingSpinner size={20} />
        ) : headlines.length === 0 ? (
          <p className="text-sm text-text-muted">No headlines yet.</p>
        ) : (
          <ul className="space-y-2">
            {headlines.map((story) => (
              <li key={story.id} className="text-sm leading-snug text-text line-clamp-2">
                {story.title}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
