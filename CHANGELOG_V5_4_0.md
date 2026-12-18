> Historical release notes only. Superseded by the current automatic DEMO/LIVE implementation documented in README.md.

# QUANT PILOT V5.4.0

- Added companion heartbeat endpoint and dashboard diagnosis states including phone-captured versus backend-uploaded counts.
- Updated Android companion to report capture status, dimensions, frame counts and AI connection state every 5 seconds.
- Reworked dashboard into a visible simple broker + contract + demo trade workspace.
- DEMO is virtual/paper only.
- REAL ACCOUNT mode exposes read-only Zerodha/Angel One balances, positions and quote data; live order routes remain server-side locked.
- Added a read-only account summary endpoint for Kite Connect and Angel One SmartAPI.
- Upgraded native capture APK version to 1.2.0.
- Added private GitHub setup and APK artifact download commands.
