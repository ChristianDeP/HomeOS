import apiClient from "./client";
import type { NewsFeed } from "../types";

export async function fetchNews(): Promise<NewsFeed> {
  const response = await apiClient.get<NewsFeed>("/news");
  return response.data;
}
