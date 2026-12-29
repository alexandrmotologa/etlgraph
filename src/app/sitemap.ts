import type { MetadataRoute } from "next";

export default function sitemap(): MetadataRoute.Sitemap {
  const baseUrl = "https://etlgraph.vercel.app";
  return [
    { url: `${baseUrl}/`, changeFrequency: "weekly", priority: 1.0 },
    { url: `${baseUrl}/quarantine`, changeFrequency: "weekly", priority: 0.7 },
    { url: `${baseUrl}/records`, changeFrequency: "weekly", priority: 0.7 },
  ];
}
