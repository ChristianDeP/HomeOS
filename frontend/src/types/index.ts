export interface Member {
  id: number;
  name: string;
  colour: string;
  avatar_url: string | null;
  created_at: string;
}

export interface MemberSummary {
  id: number;
  name: string;
  colour: string;
  avatar_url: string | null;
}

export interface Task {
  id: number;
  title: string;
  assigned_to: number | null;
  is_completed: boolean;
  completed_at: string | null;
  reminder_at: string | null;
  recurrence: string;
  created_at: string;
  member: MemberSummary | null;
}

export interface Note {
  id: number;
  content: string;
  author_id: number | null;
  created_at: string;
  author: MemberSummary | null;
}

export interface Birthday {
  id: number;
  name: string;
  month: number;
  day: number;
  created_at: string;
}

export interface UpcomingBirthday {
  id: number;
  name: string;
  month: number;
  day: number;
  days_until: number;
}

export interface ScheduleEvent {
  id: number;
  title: string;
  event_date: string;
  time: string | null;
  location: string | null;
  source_url: string;
  needs_review: boolean;
  provider: string;
}

export interface CalendarDateResponse {
  date: string;
  tasks: Task[];
  birthdays: Birthday[];
  events: ScheduleEvent[];
}

export interface EmailProviderStatus {
  configured: boolean;
  connected: boolean;
  email: string | null;
  last_error: string | null;
  last_synced_at: string | null;
}

export interface EmailStatus {
  gmail: EmailProviderStatus;
  outlook: EmailProviderStatus;
  public_url: string;
  gmail_redirect_uri: string;
  outlook_redirect_uri: string;
}

export interface TideEvent {
  time: string;
  height_m: number;
  type: "high" | "low" | string;
}

export interface HourlyWeather {
  time: string;
  temperature: number;
  rain_chance: number;
  weather_code: number;
  wind_speed: number;
  wind_direction: number;
}

export interface Weather {
  temperature: number;
  condition: string;
  icon: string;
  wind_speed: number;
  wind_direction: number;
  wind_compass: string;
  feels_like: number;
  rain_chance: number;
  temp_high: number;
  temp_low: number;
  is_day: boolean;
  location: string;
  latitude: number;
  longitude: number;
  hourly: HourlyWeather[];
  tides: TideEvent[];
  tide_source: string;
  tide_note: string;
}

export interface PrayerTime {
  name: string;
  time: string;
}

export interface PrayerTimes {
  prayers: PrayerTime[];
  current_prayer: string | null;
  hijri_date: string | null;
}

export type BinIconType = "general" | "garden" | "recycling" | "paper" | "food";

export type BinScheduleType = "weekly" | "week_a" | "week_b";

export interface Bin {
  id: number;
  name: string;
  colour: string;
  icon: BinIconType;
  schedule: BinScheduleType;
  put_out_date: string | null;
  created_at: string;
}

export interface BinSummary {
  id: number;
  name: string;
  colour: string;
  icon: BinIconType;
  schedule: BinScheduleType;
  put_out: boolean;
}

export interface BinSettings {
  collection_weekday: number;
  week_a_date: string;
}

export interface BinCollection {
  date: string;
  days_until: number;
  week_label: "A" | "B";
  bins: BinSummary[];
}

export interface BinScheduleResponse {
  alternating: boolean;
  collections: BinCollection[];
}

export interface NewsSource {
  name: string;
  url: string;
}

export interface NewsStory {
  id: string;
  title: string;
  summary: string;
  body: string;
  sources: NewsSource[];
}

export interface NewsFeed {
  stories: NewsStory[];
  source_note: string;
}
