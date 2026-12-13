import type { Layer, Route, SeverityLevel } from "../lib/quality-types";
export const RouteBadge = ({ route }: { route: Route }) => <span className={`badge ${route.toLowerCase().replaceAll(" ", "-")}`}>{route}</span>;
export const SeverityBadge = ({ severity }: { severity: SeverityLevel }) => <span className={`badge severity-${severity.toLowerCase()}`}>{severity}</span>;
export const LayerBadge = ({ layer }: { layer: Layer }) => <span className="badge layer">{layer}</span>;
