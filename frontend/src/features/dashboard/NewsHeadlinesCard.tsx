import { useNavigate } from "react-router-dom";
import { Card, LoadingSpinner } from "../../components";
import { useNews } from "../../hooks/useNews";

export default function NewsHeadlinesCard() {
  const navigate = useNavigate();
  const { data, isLoading } = useNews();
  const lead = data?.stories?.[0];

  return (
    <div className="h-full min-h-[11rem]">
      <Card title="News" onClick={() => navigate("/news")}>
        {isLoading ? (
          <LoadingSpinner size={20} />
        ) : !lead ? (
          <p className="text-sm text-text-muted font-news">No headlines yet.</p>
        ) : (
          <div className="space-y-2">
            <h4 className="font-news text-base sm:text-lg font-bold leading-snug text-text line-clamp-3">
              {lead.title}
            </h4>
            <p className="font-news text-sm text-text-muted leading-relaxed line-clamp-4">
              {lead.summary}
            </p>
          </div>
        )}
      </Card>
    </div>
  );
}