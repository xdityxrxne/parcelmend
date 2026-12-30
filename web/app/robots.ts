import type { MetadataRoute } from "next";
import { SITE } from "@/lib/site";

export default function robots(): MetadataRoute.Robots {
  // Approvals and history belong to one visitor, so there is nothing in them to index
  return { rules: { userAgent: "*", allow: "/", disallow: ["/api/", "/approvals", "/runs"] }, sitemap: `${SITE}/sitemap.xml` };
}
