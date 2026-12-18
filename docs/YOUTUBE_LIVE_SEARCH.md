# YouTube current-LIVE discovery

The dashboard provides four searches and a custom query. The backend passes a length-limited query to yt-dlp as one argument; it does not invoke a shell or accept arbitrary URLs as search commands. The endpoint returns only flat-search entries marked `is_live=true` or `live_status=is_live` with public availability.

Results contain the video URL, channel name/home URL, title and discovery timestamp. A result can be saved to the 50-entry catalogue. The backend scheduler runs immediately at startup and every 15 minutes, plus an optional custom query saved from the dashboard. New public live channels are saved automatically. It starts at most one analysis feed total. An auto-managed feed is stopped only after full yt-dlp metadata confirms that it is no longer live; a transient network error remains UNKNOWN and does not stop it. This continues when the browser is closed.

Preset searches:

- `NIFTY BANKNIFTY OPTION BUYING LIVE`
- `NIFTY BANKNIFTY SENSEX OPTION BUYING LIVE`
- `GOLD BTCUSD TRADING LIVE`
- `FOREX GOLD BTCUSD TRADING LIVE`

Any custom search text from the user is accepted up to 160 characters. Searches return at most 10 results. No result means no verified current public livestream was found; the app never substitutes an old recording.
