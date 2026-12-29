import type { MetadataRoute } from "next";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: ["/", "/quarantine", "/records"],
      disallow: ["/api/"],
    },
    sitemap: "https://etlgraph.vercel.app/sitemap.xml",
  };
}
