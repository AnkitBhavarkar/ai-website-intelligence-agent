import { ExternalLink } from "lucide-react";

interface SourceChipsProps {
  urls: string[];
}

export function SourceChips({ urls }: SourceChipsProps) {
  if (!urls || urls.length === 0) return null;

  return (
    <div className="source-list">
      {urls.map((url) => {
        let label = url;
        try {
          const parsed = new URL(url);
          label = parsed.pathname === "/" ? parsed.hostname : parsed.pathname;
        } catch {
          // keep raw string
        }
        return (
          <a
            key={url}
            href={url}
            target="_blank"
            rel="noopener noreferrer"
            className="source-pill"
            title={url}
          >
            <span>{label}</span>
            <ExternalLink size={11} />
          </a>
        );
      })}
    </div>
  );
}
