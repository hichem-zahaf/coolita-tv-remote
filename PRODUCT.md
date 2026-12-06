# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
Primary user: the TV owner, controlling their own Coolita/Skyworth E3A TV from a phone or laptop on the same local network. Single user, home environment.

## Product Purpose
A web-based remote control that replaces the physical TV remote. Provides full control over the TV via the Coolink protocol: navigation (D-pad), volume, media keys, menu/back/home, voice commands, and an on-screen keyboard. Must be compact enough to fit on one phone screen without scrolling.

## Positioning
The only way to control this TV from a browser — the physical remote is the only other option. Unlike generic remote apps, this is purpose-built for the Coolita/Skyworth E3A using the reverse-engineered Coolink protocol.

## Operating Context
Used from the couch on a phone or laptop. The TV is on the same LAN as the PC running the app (the PC may be wired while the TV is on Wi-Fi). The web app runs in a Docker container on the user's PC. The TV's Coolink port is dynamic (discovered via mDNS, with a subnet scan fallback).

## Capabilities and Constraints
- Key injection via Coolink `inject_keycode` (Android key codes)
- Voice control via `voice_ctrl` action
- Real-time connection status via WebSocket
- mDNS discovery for dynamic TV port
- Must be compact: fit on one phone screen without scrolling
- Dark theme preferred
- Mobile-first (thumb-friendly)
- No text input via key codes (TV uses on-screen letter picker)

## Brand Commitments
None established. Functional, clean, modern aesthetic.

## Product Principles
1. Compact: everything visible without scrolling on a phone screen
2. Fast: one tap per action, minimal latency
3. Reliable: auto-reconnect, show connection status
4. Clear: immediate visual feedback for every button press