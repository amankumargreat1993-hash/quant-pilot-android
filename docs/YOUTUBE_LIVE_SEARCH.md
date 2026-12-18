# YouTube current-LIVE discovery

The dashboard provides four searches and a custom query. The backend passes a length-limited query to yt-dlp as one argument; it does not invoke a shell or accept arbitrary URLs as search commands. The endpoint returns only flat-search entries marked `is_live=true` or `live_status=is_live` with public availability.

Results contain the video URL, channel name/home URL, title and discovery timestamp. A result can be saved to the 50-entry catalogue. The backend scheduler runs immediately at startup and every 15 minutes, plus an optional custom query saved from the dashboard. It inspects up to 30 search candidates per query. It returns up to five public confirmed-live videos with at least 500 concurrent live viewers, ranked by that live count. If none of the current-live results for a query reach 500, it falls back to the top five by concurrent viewers when known, then lifetime views, then YouTube search order. Lifetime views are never treated as current live viewers. The supervisor fills available capture slots up to the 10-feed hard ceiling (5 NSE + 5 MT5), subject to the current adaptive CPU/RAM admission limit; shared Qwen and Whisper inference is time-sliced, not real-time on every feed. An auto-managed feed is stopped only after full yt-dlp metadata confirms that it is no longer live; a transient network error remains UNKNOWN and does not stop it. This continues when the browser is closed.

Preset searches:

- `NIFTY BANKNIFTY OPTION BUYING LIVE`
- `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`
- `GOLD BTCUSD TRADING LIVE`
- `FOREX GOLD BTCUSD TRADING LIVE`

Any custom search text from the user is accepted up to 160 characters. Searches return at most five selected results per query. No result means no verified current public livestream was found; the app never substitutes an old recording.
