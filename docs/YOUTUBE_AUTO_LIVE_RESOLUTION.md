# YouTube channel auto-live resolution

Enter a channel home URL such as `https://www.youtube.com/@handle`, a `/live` URL, URL without scheme, `@handle`, `UC...` channel ID, exact channel display name, or direct livestream watch URL.

Channel URLs, handles and IDs resolve through the channel's `/live` endpoint. A plain display name is searched with yt-dlp and accepted only when exactly one result has a matching channel/uploader label and a valid channel URL or ID. Partial and ambiguous names fail; use the intended @handle instead.

Only a currently active public broadcast is accepted for channel inputs. Scheduled, ended, old-upload, private and inaccessible members-only streams fail closed. Direct public watch URLs continue to work. The same channel identity is re-resolved after reconnect so the next broadcast can be followed automatically. Access controls, login requirements and DRM are not bypassed.

Channel resolution is not trade authorization; normal market/source matching, presenter command validation, quote freshness and Demo-only execution gates still apply.

Hardware note: this Windows i3-7100 / 8 GB profile supports 50 saved channel definitions and a hard ceiling of 10 capture feeds total (maximum five NSE_OPTIONS and five MT5), subject to runtime CPU/RAM headroom. Feeds share one Qwen and one Whisper lane, so ten-feed capture is not ten simultaneous real-time AI analyses. Streams below verified 480p are rejected.


## Live search from the dashboard

The desktop dashboard also provides four search presets (NIFTY/BANKNIFTY options; NIFTY/BANKNIFTY/SENSEX options; GOLD/BTCUSD; FOREX/GOLD/BTCUSD) and a custom query. Only entries reported by yt-dlp as currently live are listed. A result can be saved as a channel, then started in the selected market. Search results are re-resolved when the feed starts; scheduled or ended videos are never treated as active streams.
