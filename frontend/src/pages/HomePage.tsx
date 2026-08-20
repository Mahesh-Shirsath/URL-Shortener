import { useEffect, useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import {
  PUBLIC_BASE,
  clearToken,
  createUrl,
  fetchMe,
  listUrls,
  type ShortLink,
  type UserPublic,
} from "../api";

export function HomePage() {
  const navigate = useNavigate();
  const [user, setUser] = useState<UserPublic | null>(null);
  const [links, setLinks] = useState<ShortLink[]>([]);
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function refresh() {
    const me = await fetchMe();
    setUser(me);
    setLinks(await listUrls());
  }

  useEffect(() => {
    refresh().catch(() => {
      clearToken();
      navigate("/login");
    });
  }, [navigate]);

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await createUrl(url);
      setUrl("");
      setLinks(await listUrls());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Create failed");
    } finally {
      setBusy(false);
    }
  }

  function logout() {
    clearToken();
    navigate("/login");
  }

  if (!user) {
    return <main className="home">Loading…</main>;
  }

  return (
    <main className="home">
      <header className="top">
        <div>
          <h1>URL Shortener</h1>
          <p className="muted">{user.email}</p>
        </div>
        <button type="button" className="ghost" onClick={logout}>
          Log out
        </button>
      </header>

      <section>
        <h2>Create short link</h2>
        <form className="row" onSubmit={onCreate}>
          <input
            type="url"
            placeholder="https://example.com/long/path"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            required
          />
          <button type="submit" disabled={busy}>
            Shorten
          </button>
        </form>
        {error ? <p className="error">{error}</p> : null}
      </section>

      <section>
        <h2>Your links</h2>
        {links.length === 0 ? (
          <p className="muted">No links yet.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Short</th>
                <th>Target</th>
                <th>Clicks</th>
              </tr>
            </thead>
            <tbody>
              {links.map((link) => {
                const shortHref = `${PUBLIC_BASE}/r/${link.short_code}`;
                return (
                  <tr key={link.id}>
                    <td>
                      <a href={shortHref} target="_blank" rel="noreferrer">
                        {link.short_code}
                      </a>
                    </td>
                    <td className="target">{link.target_url}</td>
                    <td>{link.click_count}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </section>
    </main>
  );
}
