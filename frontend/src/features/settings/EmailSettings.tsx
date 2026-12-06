import { useSearchParams } from "react-router-dom";
import { Card, Button } from "../../components";
import { useDisconnectEmail, useEmailEvents, useEmailStatus, useRemoveEmailEvent } from "../../hooks/useEmail";
import type { EmailProviderStatus, ScheduleEvent } from "../../types";

const PROVIDERS = [
  { id: "gmail" as const, label: "Gmail", redirectKey: "gmail_redirect_uri" as const },
  { id: "outlook" as const, label: "Outlook", redirectKey: "outlook_redirect_uri" as const },
];

function formatWhen(event: ScheduleEvent): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(event.event_date);
  const year = match?.[1];
  const month = match?.[2];
  const day = match?.[3];
  if (!year || !month || !day) {
    return event.time ? `${event.event_date} ${event.time}` : event.event_date;
  }
  const label = new Intl.DateTimeFormat("en-GB", {
    timeZone: "UTC",
    day: "numeric",
    month: "short",
  }).format(new Date(Date.UTC(Number(year), Number(month) - 1, Number(day))));
  return event.time ? `${label} ${event.time}` : label;
}

function ProviderRow({
  label,
  provider,
  status,
  redirectUri,
}: {
  label: string;
  provider: "gmail" | "outlook";
  status: EmailProviderStatus;
  redirectUri: string;
}) {
  const disconnect = useDisconnectEmail();

  return (
    <div className="py-3 border-b border-border last:border-b-0">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-lg font-semibold">{label}</p>
          <p className="text-sm text-text-muted">
            {status.connected
              ? status.email || "Connected"
              : status.configured
                ? "Not connected"
                : "Add credentials in .env to connect"}
          </p>
        </div>
        {status.connected ? (
          <Button
            variant="danger"
            disabled={disconnect.isPending}
            onClick={() => disconnect.mutate(provider)}
          >
            Disconnect
          </Button>
        ) : (
          <Button
            disabled={!status.configured}
            onClick={() => {
              window.location.assign(`/api/v1/email/connect/${provider}`);
            }}
          >
            Connect
          </Button>
        )}
      </div>
      {status.last_error && (
        <p className="text-sm text-danger mt-2">{status.last_error}</p>
      )}
      {!status.connected && (
        <p className="text-xs text-text-muted mt-2 break-all">
          Redirect URI: {redirectUri}
        </p>
      )}
    </div>
  );
}

export default function EmailSettings() {
  const [params] = useSearchParams();
  const notice = params.get("email");
  const { data: status, isLoading, isError } = useEmailStatus();
  const { data: events = [] } = useEmailEvents();
  const removeEvent = useRemoveEmailEvent();

  return (
    <Card title="Email">
      <p className="text-sm text-text-muted mb-3">
        Optional. Confirmed bookings, reservations, appointments, accepted invites, tickets and flights are added to the schedule. HomeOS works fully with nothing connected. New mail is checked every 15 minutes.
      </p>

      {notice === "connected" && (
        <p className="text-sm text-primary mb-3">Email connected. Confirmed events will appear on the schedule.</p>
      )}
      {notice === "error" && (
        <p className="text-sm text-danger mb-3">Email couldn't be connected. Check the OAuth settings and try again.</p>
      )}
      {notice === "setup" && (
        <p className="text-sm text-danger mb-3">
          Add the client id and secret for that provider in your local .env, then restart Docker Compose.
        </p>
      )}

      {isLoading && <p className="text-sm text-text-muted">Loading...</p>}
      {isError && (
        <p className="text-sm text-text-muted">Email settings couldn't be loaded. The rest of HomeOS still works.</p>
      )}

      {status && (
        <div>
          <p className="text-xs text-text-muted mb-2 break-all">
            Public URL: {status.public_url}
          </p>
          {PROVIDERS.map((provider) => (
            <ProviderRow
              key={provider.id}
              label={provider.label}
              provider={provider.id}
              status={status[provider.id]}
              redirectUri={status[provider.redirectKey]}
            />
          ))}
        </div>
      )}

      <h4 className="text-sm font-semibold text-text-muted mt-4 mb-2">Recently added</h4>
      {events.length === 0 ? (
        <p className="text-sm text-text-muted">No events added yet.</p>
      ) : (
        <div className="space-y-1">
          {events.map((event) => (
            <div key={event.id} className="flex items-center justify-between gap-3 py-1">
              <div className="min-w-0">
                <a
                  href={event.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="text-sm text-primary"
                >
                  {event.title}
                </a>
                <p className="text-xs text-text-muted">
                  {formatWhen(event)}
                  {event.location ? ` · ${event.location}` : ""}
                </p>
              </div>
              <button
                type="button"
                onClick={() => removeEvent.mutate(event.id)}
                className="min-h-[48px] px-3 text-danger font-semibold shrink-0"
              >
                Remove
              </button>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}
