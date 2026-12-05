import type { MetadataRoute } from "next";
import { navigation, siteUrl } from "../lib/site";
export const dynamic = "force-static";
export default function sitemap(): MetadataRoute.Sitemap { return ["/", ...navigation.map(([path]) => path)].map(path => ({ url: `${siteUrl}${path}` })); }
