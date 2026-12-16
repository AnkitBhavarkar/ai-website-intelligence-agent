import { FormEvent, useState } from "react";
import { Globe, Loader2, Search } from "lucide-react";

interface DomainFormProps {
  loading: boolean;
  onSubmit: (domain: string, maxPages: number) => void;
}

const SAMPLE_DOMAINS = ["postman.com", "supabase.com", "vapi.ai"];

export function DomainForm({ loading, onSubmit }: DomainFormProps) {
  const [domain, setDomain] = useState("");
  const [maxPages, setMaxPages] = useState(6);

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!domain.trim() || loading) return;
    onSubmit(domain.trim(), maxPages);
  };

  return (
    <div className="card">
      <form className="search-form" onSubmit={handleSubmit}>
        <div className="input-wrap">
          <Globe size={18} color="#9ca3af" />
          <input
            type="text"
            value={domain}
            onChange={(e) => setDomain(e.target.value)}
            placeholder="Enter company domain (e.g. supabase.com, postman.com, vapi.ai)"
            disabled={loading}
            aria-label="Company domain"
          />
        </div>

        <select
          className="select-pages"
          value={maxPages}
          onChange={(e) => setMaxPages(Number(e.target.value))}
          disabled={loading}
          aria-label="Max pages to scrape"
        >
          <option value={3}>Up to 3 pages</option>
          <option value={6}>Up to 6 pages</option>
          <option value={10}>Up to 10 pages</option>
        </select>

        <button className="btn-primary" type="submit" disabled={loading || !domain.trim()}>
          {loading ? (
            <>
              <Loader2 size={17} className="spin" />
              Analyzing...
            </>
          ) : (
            <>
              <Search size={17} />
              Analyze Website
            </>
          )}
        </button>
      </form>

      <div className="quick-chips">
        <span>Try sample domains:</span>
        {SAMPLE_DOMAINS.map((sample) => (
          <button
            key={sample}
            type="button"
            className="chip-btn"
            disabled={loading}
            onClick={() => {
              setDomain(sample);
              onSubmit(sample, maxPages);
            }}
          >
            {sample}
          </button>
        ))}
      </div>
    </div>
  );
}
